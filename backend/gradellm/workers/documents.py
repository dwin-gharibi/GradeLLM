from __future__ import annotations

import io
import json
import re
import zipfile
from itertools import pairwise

from gradellm.core.enums import AssetKind, Modality, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import (
    BaseWorker,
    WorkerContext,
    WorkerResult,
    asset_bytes,
    register_worker,
)

_WORD_RE = re.compile(r"\b[\w'-]+\b", re.UNICODE)
_SENTENCE_RE = re.compile(r"[.!?؟۔]+[\s\n]")
_CITATION_RE = re.compile(r"\[\d+\]|\([A-Z][A-Za-z\-]+,?\s+\d{4}\)|\[[A-Za-z]+\d{4}\]")
_URL_RE = re.compile(r"https?://[^\s)>\]]+")


@register_worker
class TextStatisticsWorker(BaseWorker):
    name = "doc.statistics"
    version = "0.3.0"
    accepts = (AssetKind.MARKDOWN, AssetKind.DOCUMENT, AssetKind.PDF)
    produces = (
        "doc.word_count",
        "doc.sentence_count",
        "doc.avg_sentence_length",
        "doc.citation_count",
        "doc.url_count",
    )
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        text = (asset.text if asset else "") or ""
        packaged = asset and asset.path.lower().endswith((".docx", ".odt"))
        if packaged:
            from defusedxml.ElementTree import fromstring

            member = (
                "word/document.xml" if asset.path.lower().endswith(".docx") else "content.xml"
            )
            try:
                with zipfile.ZipFile(io.BytesIO(asset_bytes(asset))) as archive:
                    if archive.getinfo(member).file_size > 8 * 1024 * 1024:
                        raise ValueError("Document text exceeds the extraction limit.")
                    root = fromstring(archive.read(member))
                text = "\n".join("".join(p.itertext()) for p in root.findall(".//{*}p"))[
                    :200_000
                ]
            except (OSError, KeyError, ValueError, zipfile.BadZipFile, SyntaxError) as exc:
                evidence.error(
                    "doc.unreadable", f"Could not read {asset.path}: {type(exc).__name__}"
                )
                return WorkerResult()
        if not text.strip():
            evidence.observation(
                "doc.empty", {}, summary="No extractable text in this document."
            )
            return WorkerResult(output={"word_count": 0})

        words = _WORD_RE.findall(text)
        sentences = [s for s in _SENTENCE_RE.split(text) if s.strip()]
        citations = _CITATION_RE.findall(text)
        urls = _URL_RE.findall(text)

        min_words = int(ctx.option("min_words", 0) or 0)
        max_words = int(ctx.option("max_words", 0) or 0)
        normalized = None
        if min_words:
            normalized = min(1.0, len(words) / min_words)
        evidence.metric(
            "doc.word_count",
            len(words),
            normalized=normalized,
            summary=f"{len(words)} words",
        )
        if min_words and len(words) < min_words:
            evidence.violation(
                "doc.below_minimum_length",
                f"The document is {len(words)} words, below the required {min_words}.",
                severity=Severity.HIGH,
                modality=Modality.RULE,
            )
        if max_words and len(words) > max_words:
            evidence.violation(
                "doc.above_maximum_length",
                f"The document is {len(words)} words, above the {max_words} limit.",
                severity=Severity.MEDIUM,
                modality=Modality.RULE,
            )

        evidence.metric(
            "doc.sentence_count", len(sentences), summary=f"{len(sentences)} sentences"
        )

        if sentences:
            avg = len(words) / len(sentences)
            evidence.metric(
                "doc.avg_sentence_length",
                round(avg, 2),
                normalized=1.0 if 12 <= avg <= 25 else max(0.0, 1 - abs(avg - 18) / 25),
                summary=f"Average sentence length {avg:.1f} words",
            )

        evidence.metric(
            "doc.citation_count",
            len(citations),
            summary=f"{len(citations)} inline citation(s) detected",
        )
        evidence.metric("doc.url_count", len(urls), summary=f"{len(urls)} URL(s) referenced")

        if len(words) > 500 and not citations and not urls:
            evidence.violation(
                "doc.no_references",
                "A substantial document with no citations or references.",
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        return WorkerResult(
            output={
                "word_count": len(words),
                **({"text": text} if packaged else {}),
                "sentence_count": len(sentences),
                "citation_count": len(citations),
                "url_count": len(urls),
            }
        )


@register_worker
class MarkdownStructureWorker(BaseWorker):
    name = "doc.markdown"
    version = "0.2.0"
    accepts = (AssetKind.MARKDOWN,)
    produces = ("md.heading_count", "md.structure_valid", "md.code_block_count")
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        text = (asset.text if asset else "") or ""
        if not text.strip():
            return WorkerResult()

        lines = text.splitlines()
        headings: list[tuple[int, str, int]] = []
        in_fence = False
        fences = 0
        for index, line in enumerate(lines, start=1):
            if line.lstrip().startswith("```"):
                in_fence = not in_fence
                fences += 1
                continue
            if in_fence:
                continue
            match = re.match(r"^(#{1,6})\s+(.*)$", line)
            if match:
                headings.append((len(match.group(1)), match.group(2).strip(), index))

        evidence.metric(
            "md.heading_count",
            len(headings),
            normalized=min(1.0, len(headings) / 3) if len(headings) < 3 else 1.0,
            summary=f"{len(headings)} headings",
        )
        evidence.metric(
            "md.code_block_count", fences // 2, summary=f"{fences // 2} code blocks"
        )

        if in_fence:
            evidence.violation(
                "md.unclosed_fence",
                "A fenced code block is never closed.",
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        skips = [
            {"from": prev[0], "to": current[0], "heading": current[1], "line": current[2]}
            for prev, current in pairwise(headings)
            if current[0] > prev[0] + 1
        ]
        if skips:
            evidence.violation(
                "md.heading_hierarchy",
                f"{len(skips)} heading level jump(s) - e.g. H{skips[0]['from']} straight to H{skips[0]['to']}.",
                severity=Severity.LOW,
                modality=Modality.STATIC,
                locator={"path": asset.path, "line": skips[0]["line"]},
            )
        elif headings:
            evidence.satisfaction(
                "md.structure_valid",
                "Heading hierarchy is well formed.",
                modality=Modality.STATIC,
            )

        empty_links = re.findall(r"\[([^\]]*)\]\(\s*\)", text)
        if empty_links:
            evidence.violation(
                "md.empty_link",
                f"{len(empty_links)} link(s) have an empty target.",
                severity=Severity.LOW,
                modality=Modality.STATIC,
            )

        images = re.findall(r"!\[([^\]]*)\]\(", text)
        missing_alt = [alt for alt in images if not alt.strip()]
        if missing_alt:
            evidence.violation(
                "a11y.missing_alt_text",
                f"{len(missing_alt)} image(s) have no alt text.",
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        return WorkerResult(
            output={
                "headings": len(headings),
                "code_blocks": fences // 2,
                "hierarchy_ok": not skips,
            }
        )


@register_worker
class PdfExtractWorker(BaseWorker):
    name = "doc.pdf"
    version = "0.3.0"
    accepts = (AssetKind.PDF,)
    produces = ("pdf.page_count", "pdf.has_text_layer", "pdf.metadata")
    estimated_duration_s = 5

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        if asset is None:
            return WorkerResult()

        try:
            from pypdf import PdfReader
        except ImportError:
            evidence.error("pdf.reader_missing", "pypdf is not installed.")
            return WorkerResult()

        try:
            reader = PdfReader(io.BytesIO(asset_bytes(asset)))
        except Exception as exc:
            evidence.error("pdf.unreadable", f"The PDF could not be opened: {exc}")
            return WorkerResult()

        page_count = len(reader.pages)
        evidence.metric("pdf.page_count", page_count, summary=f"{page_count} pages")

        pages_text: list[str] = []
        for index, page in enumerate(reader.pages, start=1):
            try:
                pages_text.append(page.extract_text() or "")
            except Exception:
                pages_text.append("")
                evidence.observation(
                    "pdf.page_extract_failed",
                    {"page": index},
                    summary=f"Text extraction failed on page {index}.",
                )

        combined = "\n\n".join(pages_text).strip()
        has_text = bool(combined)
        if has_text:
            evidence.satisfaction(
                "pdf.has_text_layer",
                "The PDF has a selectable text layer.",
                modality=Modality.STATIC,
            )
        else:
            evidence.violation(
                "pdf.no_text_layer",
                "The PDF has no text layer; it is likely a scan and needs OCR.",
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        metadata = {}
        try:
            raw_metadata = reader.metadata or {}
            metadata = {str(key).lstrip("/"): str(value) for key, value in raw_metadata.items()}
        except Exception:
            pass
        if metadata:
            evidence.observation(
                "pdf.metadata", metadata, summary="PDF document metadata extracted."
            )

        return WorkerResult(
            output={
                "page_count": page_count,
                "has_text": has_text,
                "text": combined[:200_000],
                "per_page_lengths": [len(t) for t in pages_text],
            }
        )


@register_worker
class NotebookWorker(BaseWorker):
    name = "notebook.analyze"
    version = "0.2.0"
    accepts = (AssetKind.NOTEBOOK,)
    produces = (
        "nb.cell_count",
        "nb.code_cell_count",
        "nb.markdown_ratio",
        "nb.execution_order_valid",
        "nb.has_errors",
    )
    estimated_duration_s = 2

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        if asset is None or not asset.text:
            return WorkerResult()

        try:
            notebook = json.loads(asset.text)
        except (json.JSONDecodeError, ValueError) as exc:
            evidence.violation(
                "nb.invalid_json",
                f"The notebook is not valid JSON: {exc}",
                severity=Severity.CRITICAL,
                modality=Modality.STATIC,
            )
            return WorkerResult()

        cells = notebook.get("cells", [])
        code_cells = [c for c in cells if c.get("cell_type") == "code"]
        markdown_cells = [c for c in cells if c.get("cell_type") == "markdown"]

        evidence.metric("nb.cell_count", len(cells), summary=f"{len(cells)} cells")
        evidence.metric(
            "nb.code_cell_count", len(code_cells), summary=f"{len(code_cells)} code cells"
        )

        ratio = len(markdown_cells) / max(1, len(cells))
        evidence.metric(
            "nb.markdown_ratio",
            round(ratio, 4),
            normalized=min(1.0, ratio / 0.3),
            summary=f"{ratio:.0%} of cells are explanatory markdown",
        )

        counts = [
            c.get("execution_count") for c in code_cells if c.get("execution_count") is not None
        ]
        if counts and counts == sorted(counts):
            evidence.satisfaction(
                "nb.execution_order_valid",
                "Cells were executed in top-to-bottom order.",
                modality=Modality.STATIC,
            )
        elif counts:
            evidence.violation(
                "nb.execution_order_valid",
                "Cells were executed out of order; the notebook may not reproduce.",
                severity=Severity.HIGH,
                modality=Modality.STATIC,
            )

        unexecuted = [c for c in code_cells if c.get("execution_count") is None]
        if unexecuted:
            evidence.violation(
                "nb.unexecuted_cells",
                f"{len(unexecuted)} code cell(s) were never executed.",
                severity=Severity.MEDIUM,
                modality=Modality.STATIC,
            )

        errors = [
            output
            for cell in code_cells
            for output in cell.get("outputs", [])
            if output.get("output_type") == "error"
        ]
        if errors:
            evidence.violation(
                "nb.has_errors",
                f"{len(errors)} cell(s) ended in an uncaught error "
                f"(first: {errors[0].get('ename', 'unknown')}).",
                severity=Severity.HIGH,
                modality=Modality.EXECUTION,
            )
        else:
            evidence.satisfaction(
                "nb.no_errors",
                "No cell outputs contain errors.",
                modality=Modality.EXECUTION,
            )

        images = [
            output
            for cell in code_cells
            for output in cell.get("outputs", [])
            if "image/png" in (output.get("data") or {})
        ]
        evidence.metric(
            "nb.figure_count",
            len(images),
            summary=f"{len(images)} rendered figure(s)",
        )

        return WorkerResult(
            output={
                "cells": len(cells),
                "code_cells": len(code_cells),
                "markdown_ratio": round(ratio, 4),
                "errors": len(errors),
                "figures": len(images),
            }
        )
