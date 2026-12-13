from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from itertools import pairwise

from gradellm.core.enums import AssetKind, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import (
    BaseWorker,
    WorkerContext,
    WorkerResult,
    asset_bytes,
    register_worker,
)

_NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?$")
_HARD_CODED_RE = re.compile(r"^=?\s*-?\d[\d,.]*\s*$")


def _payload(ctx: WorkerContext) -> bytes:
    return asset_bytes(ctx.asset)


@register_worker
class SpreadsheetWorker(BaseWorker):
    name = "sheet.inspect"
    version = "0.2.0"
    accepts = (AssetKind.SPREADSHEET,)
    produces = (
        "sheet.sheets",
        "sheet.formula_cells",
        "sheet.formula_ratio",
        "sheet.hard_coded_in_formula_column",
        "sheet.named_ranges",
        "sheet.charts",
    )
    estimated_duration_s = 3

    MAX_CELLS = 200_000
    MIN_FORMULA_RUN = 2

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        data = _payload(ctx)
        if not data:
            evidence.observation(
                "sheet.unreadable", {}, summary="The workbook had no readable bytes."
            )
            return WorkerResult(output={"sheets": 0})

        try:
            from openpyxl import load_workbook

            from gradellm.workers.office import check_office_package

            check_office_package(data)
            book = load_workbook(io.BytesIO(data), data_only=False, read_only=False)
        except Exception as exc:
            evidence.error(
                "sheet.parse_failed",
                f"This file could not be opened as a workbook: {type(exc).__name__}: {exc}",
            )
            return WorkerResult(output={"sheets": 0})

        sheets = list(book.worksheets)
        evidence.metric(
            "sheet.sheets",
            float(len(sheets)),
            summary=f"{len(sheets)} sheet(s): {', '.join(s.title for s in sheets[:8])}",
        )

        excerpts = []
        formulas = 0
        populated = 0
        charts = 0
        truncated = False
        columns_with_formulas: Counter[tuple[str, int]] = Counter()
        literals: list[tuple[tuple[str, int], dict]] = []

        for sheet in sheets:
            charts += len(getattr(sheet, "_charts", []) or [])
            if truncated:
                continue
            for cell in sheet._cells.values():
                value = cell.value
                if value is None or value == "":
                    continue
                populated += 1
                if len(excerpts) < 400:
                    excerpts.append(f"{sheet.title}!{cell.coordinate}: {str(value)[:160]}")
                if populated > self.MAX_CELLS:
                    truncated = True
                    break
                key = (sheet.title, cell.column)
                if isinstance(value, str) and value.startswith("="):
                    formulas += 1
                    columns_with_formulas[key] += 1
                elif isinstance(value, int | float) or _HARD_CODED_RE.match(str(value)):
                    literals.append(
                        (
                            key,
                            {
                                "sheet": sheet.title,
                                "cell": cell.coordinate,
                                "value": str(value),
                            },
                        )
                    )

        hard_coded = [
            entry
            for key, entry in literals
            if columns_with_formulas[key] >= self.MIN_FORMULA_RUN
        ]

        if truncated:
            evidence.observation(
                "sheet.truncated",
                {"scanned": self.MAX_CELLS},
                summary=(
                    f"The workbook holds more than {self.MAX_CELLS:,} populated cells; "
                    "the scan stopped there."
                ),
            )

        evidence.metric("sheet.formula_cells", float(formulas), summary=f"{formulas} formulas")
        ratio = formulas / populated if populated else 0.0
        evidence.metric(
            "sheet.formula_ratio",
            round(ratio, 4),
            normalized=min(1.0, ratio * 4),
            summary=(
                f"{ratio:.1%} of populated cells are formulas " f"({formulas} of {populated})"
            ),
        )

        names = list(getattr(book, "defined_names", {}) or [])
        evidence.metric(
            "sheet.named_ranges",
            float(len(names)),
            summary=f"{len(names)} named range(s)"
            + (f": {', '.join(map(str, names[:6]))}" if names else ""),
        )
        evidence.metric("sheet.charts", float(charts), summary=f"{charts} chart(s)")

        if hard_coded:
            shown = hard_coded[:10]
            evidence.violation(
                "sheet.hard_coded_in_formula_column",
                (
                    f"{len(hard_coded)} cell(s) hold a typed-in number in a column that is "
                    "otherwise computed, which is where a spreadsheet quietly stops agreeing "
                    "with itself: " + ", ".join("{sheet}!{cell}".format(**c) for c in shown)
                ),
                severity=Severity.MEDIUM if len(hard_coded) < 10 else Severity.HIGH,
                locator={"cells": shown},
            )
        elif formulas:
            evidence.satisfaction(
                "sheet.no_hard_coded_overrides",
                "No typed-in numbers were found in computed columns.",
            )

        return WorkerResult(
            output={
                "sheets": len(sheets),
                "text": "\n".join(excerpts)[:60_000],
                "formulas": formulas,
                "populated": populated,
                "charts": charts,
                "hard_coded": len(hard_coded),
            }
        )


@register_worker
class DatasetWorker(BaseWorker):
    name = "data.profile"
    version = "0.1.0"
    accepts = (AssetKind.DATASET,)
    produces = (
        "data.rows",
        "data.columns",
        "data.missing_ratio",
        "data.duplicate_rows",
        "data.ragged_rows",
        "data.mixed_type_columns",
    )
    estimated_duration_s = 3

    MAX_ROWS = 100_000

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        text = (asset.text if asset else "") or ""
        if not text.strip():
            data = _payload(ctx) or b""
            text = data.decode("utf-8", errors="replace")
        if not text.strip():
            evidence.observation("data.empty", {}, summary="The dataset had no content.")
            return WorkerResult(output={"rows": 0})

        path = (asset.path if asset else "").lower()
        if path.endswith((".json", ".jsonl", ".ndjson")):
            return self._json(text, path, evidence)
        return self._delimited(text, evidence)

    def _delimited(self, text: str, evidence: EvidenceBuilder) -> WorkerResult:
        sample = text[:64_000]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ","
            evidence.observation(
                "data.delimiter_guessed",
                {"delimiter": delimiter},
                summary=(
                    "The delimiter could not be detected, so a comma was assumed. "
                    "A file that does not announce its own shape is a file that will "
                    "be parsed differently by the next tool that reads it."
                ),
            )

        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        if not rows:
            evidence.observation("data.empty", {}, summary="No rows.")
            return WorkerResult(output={"rows": 0})

        header, *body = rows
        body = body[: self.MAX_ROWS]
        width = len(header)

        evidence.metric("data.rows", float(len(body)), summary=f"{len(body)} data row(s)")
        evidence.metric(
            "data.columns",
            float(width),
            summary=f"{width} column(s): {', '.join(header[:8])}",
        )

        ragged = [index for index, row in enumerate(body, start=2) if len(row) != width]
        if ragged:
            evidence.violation(
                "data.ragged_rows",
                (
                    f"{len(ragged)} row(s) do not have {width} fields — first at line "
                    f"{ragged[0]}. Every reader will disagree about what those rows mean."
                ),
                severity=Severity.HIGH,
                locator={"lines": ragged[:20]},
            )
        else:
            evidence.satisfaction("data.rectangular", f"Every row has {width} fields.")

        cells = sum(len(row) for row in body) or 1
        blanks = sum(1 for row in body for cell in row if not cell.strip())
        missing = blanks / cells
        evidence.metric(
            "data.missing_ratio",
            round(missing, 4),
            normalized=1.0 - min(1.0, missing * 5),
            summary=f"{missing:.1%} of cells are empty ({blanks} of {cells})",
        )

        seen: Counter[tuple] = Counter(tuple(row) for row in body)
        duplicates = sum(count - 1 for count in seen.values() if count > 1)
        evidence.metric(
            "data.duplicate_rows",
            float(duplicates),
            normalized=1.0 if not duplicates else max(0.0, 1 - duplicates / max(1, len(body))),
            summary=f"{duplicates} duplicate row(s)",
        )

        mixed = self._mixed_columns(header, body)
        if mixed:
            evidence.violation(
                "data.mixed_type_columns",
                (
                    f"{len(mixed)} column(s) mix numbers and text: {', '.join(mixed[:6])}. "
                    "A column that is a number most of the time and a word occasionally is "
                    "the shape that breaks an analysis silently."
                ),
                severity=Severity.MEDIUM,
                locator={"columns": mixed[:20]},
            )

        return WorkerResult(
            output={
                "rows": len(body),
                "columns": width,
                "duplicates": duplicates,
                "ragged": len(ragged),
                "mixed": len(mixed),
            }
        )

    @staticmethod
    def _mixed_columns(header: list[str], body: list[list[str]]) -> list[str]:
        mixed: list[str] = []
        for index, name in enumerate(header):
            numeric = 0
            textual = 0
            for row in body:
                if index >= len(row):
                    continue
                value = row[index].strip()
                if not value:
                    continue
                if _NUMBER_RE.match(value):
                    numeric += 1
                else:
                    textual += 1
            if numeric and textual and min(numeric, textual) / (numeric + textual) > 0.02:
                mixed.append(name or f"column {index + 1}")
        return mixed

    def _json(self, text: str, path: str, evidence: EvidenceBuilder) -> WorkerResult:
        records: list = []
        if path.endswith((".jsonl", ".ndjson")):
            for line_number, line in enumerate(text.splitlines(), start=1):
                if not line.strip():
                    continue
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    evidence.violation(
                        "data.invalid_json_line",
                        f"Line {line_number} is not valid JSON: {exc.msg}",
                        severity=Severity.HIGH,
                        locator={"line": line_number},
                    )
                    return WorkerResult(output={"rows": len(records)})
        else:
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError as exc:
                evidence.violation(
                    "data.invalid_json",
                    f"This file is not valid JSON: {exc.msg} at line {exc.lineno}",
                    severity=Severity.HIGH,
                    locator={"line": exc.lineno},
                )
                return WorkerResult(output={"rows": 0})
            records = parsed if isinstance(parsed, list) else [parsed]

        evidence.metric("data.rows", float(len(records)), summary=f"{len(records)} record(s)")

        keys: Counter[str] = Counter()
        for record in records:
            if isinstance(record, dict):
                keys.update(record.keys())
        evidence.metric(
            "data.columns",
            float(len(keys)),
            summary=f"{len(keys)} distinct key(s): {', '.join(list(keys)[:8])}",
        )

        if keys and records:
            ragged = [key for key, count in keys.items() if count != len(records)]
            if ragged:
                evidence.observation(
                    "data.optional_keys",
                    {"keys": ragged[:20]},
                    summary=(
                        f"{len(ragged)} key(s) are absent from some records: "
                        f"{', '.join(ragged[:6])}. That may be intended; it is worth "
                        "knowing before it is treated as a schema."
                    ),
                )
            else:
                evidence.satisfaction(
                    "data.consistent_keys", "Every record carries the same keys."
                )

        return WorkerResult(output={"rows": len(records), "columns": len(keys)})


@register_worker
class WebPageWorker(BaseWorker):
    name = "web.accessibility"
    version = "0.2.0"
    accepts = (AssetKind.WEBSITE, AssetKind.SOURCE_CODE)
    produces = (
        "web.headings",
        "web.images_without_alt",
        "web.inputs_without_label",
        "web.landmarks",
        "web.heading_order",
        "web.link_text",
    )
    estimated_duration_s = 2

    VAGUE_LINKS = {"click here", "here", "read more", "more", "link", "this", "download"}

    MARKUP_SUFFIXES = (".html", ".htm", ".xhtml", ".vue", ".svelte")

    def matches(self, asset) -> bool:
        if asset.kind == AssetKind.WEBSITE:
            return True
        if asset.kind != AssetKind.SOURCE_CODE:
            return False
        return asset.language == "html" or asset.path.lower().endswith(self.MARKUP_SUFFIXES)

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        text = (asset.text if asset else "") or ""
        if not text.strip():
            data = _payload(ctx) or b""
            text = data.decode("utf-8", errors="replace")
        if "<" not in text:
            evidence.observation("web.not_markup", {}, summary="No markup to inspect.")
            return WorkerResult(output={"elements": 0})

        try:
            from lxml import html as lxml_html

            tree = lxml_html.fromstring(text)
        except Exception as exc:
            evidence.error(
                "web.parse_failed",
                f"The markup could not be parsed: {type(exc).__name__}: {exc}",
            )
            return WorkerResult(output={"elements": 0})

        headings = [
            (int(element.tag[1]), (element.text_content() or "").strip())
            for element in tree.xpath("//h1|//h2|//h3|//h4|//h5|//h6")
        ]
        evidence.metric(
            "web.headings", float(len(headings)), summary=f"{len(headings)} heading(s)"
        )

        skipped = [
            (previous, current)
            for (previous, _), (current, _) in pairwise(headings)
            if current > previous + 1
        ]
        if skipped:
            evidence.violation(
                "web.heading_order",
                (
                    f"{len(skipped)} heading level(s) are skipped — h{skipped[0][0]} straight "
                    f"to h{skipped[0][1]}. A screen reader's outline is the heading levels, "
                    "so a skipped one removes a rung from the ladder."
                ),
                severity=Severity.MEDIUM,
                locator={"jumps": [list(pair) for pair in skipped[:10]]},
            )
        elif headings:
            evidence.satisfaction("web.heading_order", "Heading levels descend without gaps.")

        images = tree.xpath("//img")
        without_alt = [
            img.get("src", "")
            for img in images
            if img.get("alt") is None and img.get("role") != "presentation"
        ]
        evidence.metric(
            "web.images_without_alt",
            float(len(without_alt)),
            normalized=1.0 if not images else 1 - len(without_alt) / len(images),
            summary=f"{len(without_alt)} of {len(images)} image(s) have no alt attribute",
        )
        if without_alt:
            evidence.violation(
                "web.images_without_alt",
                (
                    f"{len(without_alt)} image(s) carry no alt text. An empty alt is a "
                    "decision ('this is decorative'); a missing one is an omission, and a "
                    "screen reader reads the filename instead."
                ),
                severity=Severity.HIGH if len(without_alt) > 3 else Severity.MEDIUM,
                locator={"images": without_alt[:10]},
            )

        labelled = {
            element.get("for") for element in tree.xpath("//label") if element.get("for")
        }
        unlabelled = [
            element.get("name") or element.get("id") or element.get("type", "input")
            for element in tree.xpath("//input|//select|//textarea")
            if element.get("type") not in {"hidden", "submit", "button"}
            and not element.get("aria-label")
            and not element.get("aria-labelledby")
            and element.get("id") not in labelled
        ]
        evidence.metric(
            "web.inputs_without_label",
            float(len(unlabelled)),
            summary=f"{len(unlabelled)} form control(s) with no accessible name",
        )
        if unlabelled:
            evidence.violation(
                "web.inputs_without_label",
                (
                    f"{len(unlabelled)} form control(s) have no label, aria-label or "
                    "aria-labelledby: "
                    f"{', '.join(str(name) for name in unlabelled[:6])}. Somebody using a "
                    "screen reader is told there is a text box and not what it is for."
                ),
                severity=Severity.HIGH,
                locator={"controls": unlabelled[:10]},
            )

        landmarks = tree.xpath(
            "//main|//nav|//header|//footer|//aside|//*[@role='main']|//*[@role='navigation']"
        )
        evidence.metric(
            "web.landmarks",
            float(len(landmarks)),
            summary=f"{len(landmarks)} landmark region(s)",
        )
        if not landmarks:
            evidence.violation(
                "web.no_landmarks",
                (
                    "No landmark regions. Without a main, nav or header there is no way to "
                    "skip to the content, so every visit starts at the top of the page."
                ),
                severity=Severity.MEDIUM,
            )

        vague = [
            (link.text_content() or "").strip()
            for link in tree.xpath("//a")
            if (link.text_content() or "").strip().lower() in self.VAGUE_LINKS
        ]
        if vague:
            evidence.violation(
                "web.link_text",
                (
                    f"{len(vague)} link(s) say only '{vague[0]}'. Links are commonly read out "
                    "of context as a list, and a list of 'click here' is a list of nothing."
                ),
                severity=Severity.LOW,
                locator={"labels": vague[:10]},
            )

        return WorkerResult(
            output={
                "headings": len(headings),
                "images": len(images),
                "images_without_alt": len(without_alt),
                "inputs_without_label": len(unlabelled),
                "landmarks": len(landmarks),
            }
        )


__all__ = ["DatasetWorker", "SpreadsheetWorker", "WebPageWorker"]
