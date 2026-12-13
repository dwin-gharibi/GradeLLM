from __future__ import annotations

import csv
import io
import json

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from gradellm.exports.base import BaseExporter, ExportScope, register_exporter
from gradellm.exports.formats.spreadsheet import csv_text

BASE_COLUMNS = (
    ("learner_id", "learner.id"),
    ("learner_name", "learner.display_name"),
    ("learner_email", "learner.email"),
    ("assignment", "assignment_slug"),
    ("run_id", "run_id"),
    ("run_status", "run_status"),
    ("submission_id", "submission_id"),
    ("attempt", "attempt"),
    ("submitted_at", "submitted_at"),
    ("is_late", "is_late"),
    ("points", "grade.points"),
    ("max_points", "grade.max_points"),
    ("percentage", "grade.percentage"),
    ("letter", "grade.letter"),
    ("passed", "grade.passed"),
    ("confidence", "grade.confidence"),
    ("interval_low", "grade.interval_low"),
    ("interval_high", "grade.interval_high"),
    ("needs_review", "grade.needs_human_review"),
    ("released_at", "grade.released_at"),
)


def _dig(row: dict, path: str):
    value = row
    for part in path.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def header_row(snapshot: dict) -> list[str]:
    columns = [name for name, _ in BASE_COLUMNS]
    for criterion in snapshot["criteria"]:
        key = criterion["key"]
        columns.extend([f"{key}.points", f"{key}.max", f"{key}.confidence"])
    return columns


def data_rows(snapshot: dict) -> list[list]:
    rows: list[list] = []
    for row in snapshot["rows"]:
        values = [_dig(row, path) for _, path in BASE_COLUMNS]
        for criterion in snapshot["criteria"]:
            cell = row["criteria"].get(criterion["key"], {})
            values.extend([cell.get("points"), cell.get("max_points"), cell.get("confidence")])
        rows.append(values)
    return rows


def _csv_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") or "0"
    if isinstance(value, str):
        return csv_text(value)
    return str(value)


@register_exporter
class CohortCsvExporter(BaseExporter):
    name = "cohort.csv"
    title = "Gradebook (CSV)"
    scope = ExportScope.COHORT
    extension = "csv"
    media_type = "text/csv; charset=utf-8"

    def render(self, snapshot: dict) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow([csv_text(name) for name in header_row(snapshot)])
        for row in data_rows(snapshot):
            writer.writerow([_csv_value(value) for value in row])
        return buffer.getvalue().encode("utf-8-sig")


@register_exporter
class CohortJsonlExporter(BaseExporter):
    name = "cohort.jsonl"
    title = "Gradebook (JSON Lines)"
    scope = ExportScope.COHORT
    extension = "jsonl"
    media_type = "application/x-ndjson"

    def render(self, snapshot: dict) -> bytes:
        lines = [
            json.dumps(
                {
                    "record": "manifest",
                    "schema_version": snapshot["schema_version"],
                    "generated_at": snapshot["generated_at"],
                    "redacted": snapshot["redacted"],
                    "assignment": snapshot["assignment"],
                    "tenant": snapshot["tenant"],
                    "criteria": snapshot["criteria"],
                },
                ensure_ascii=False,
            )
        ]
        lines.extend(
            json.dumps({"record": "row", **row}, ensure_ascii=False) for row in snapshot["rows"]
        )
        return ("\n".join(lines) + "\n").encode("utf-8")


HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(color="FFFFFF", bold=True)
REVIEW_FILL = PatternFill("solid", fgColor="FFF3CD")

WIDTHS = {
    "learner_id": 38,
    "learner_name": 24,
    "learner_email": 28,
    "assignment": 18,
    "run_id": 38,
    "submission_id": 38,
    "submitted_at": 22,
    "released_at": 22,
}
DEFAULT_WIDTH = 13


def _append(sheet, values) -> None:
    cells = []
    for value in values:
        if isinstance(value, str):
            cell = Cell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("\ufffd", value))
            cell.data_type = "s"
            cells.append(cell)
        else:
            cells.append(value)
    sheet.append(cells)


@register_exporter
class CohortXlsxExporter(BaseExporter):
    name = "cohort.xlsx"
    title = "Gradebook (Excel)"
    scope = ExportScope.COHORT
    extension = "xlsx"
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    def render(self, snapshot: dict) -> bytes:
        workbook = Workbook()
        self._gradebook_sheet(workbook.active, snapshot)
        for criterion in snapshot["criteria"]:
            self._criterion_sheet(workbook, snapshot, criterion)
        self._about_sheet(workbook, snapshot)

        buffer = io.BytesIO()
        workbook.save(buffer)
        return buffer.getvalue()

    def _gradebook_sheet(self, sheet, snapshot: dict) -> None:
        sheet.title = "Gradebook"
        headers = header_row(snapshot)
        _append(sheet, headers)
        for cell in sheet[1]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        review_index = headers.index("needs_review")
        for row in data_rows(snapshot):
            _append(sheet, [self._cell(value) for value in row])
            if row[review_index]:
                for cell in sheet[sheet.max_row]:
                    cell.fill = REVIEW_FILL

        self._finish(sheet, headers, freeze="C2")
        self._number_formats(sheet, headers)

    def _criterion_sheet(self, workbook: Workbook, snapshot: dict, criterion: dict) -> None:
        sheet = workbook.create_sheet(_sheet_title(criterion["key"]))
        headers = [
            "learner_name",
            "learner_id",
            "points",
            "max",
            "ratio",
            "confidence",
            "review",
        ]
        _append(sheet, headers)
        for cell in sheet[1]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT

        for row in snapshot["rows"]:
            cell = row["criteria"].get(criterion["key"], {})
            _append(
                sheet,
                [
                    row["learner"]["display_name"],
                    row["learner"]["id"],
                    self._cell(cell.get("points")),
                    self._cell(cell.get("max_points")),
                    self._cell(cell.get("ratio")),
                    self._cell(cell.get("confidence")),
                    "yes" if cell.get("needs_review") else "",
                ],
            )

        self._finish(sheet, headers, freeze="A2")
        for column in ("C", "D"):
            for cell in sheet[column][1:]:
                cell.number_format = "0.0"
        for column in ("E", "F"):
            for cell in sheet[column][1:]:
                cell.number_format = "0.0%"

    def _about_sheet(self, workbook: Workbook, snapshot: dict) -> None:
        sheet = workbook.create_sheet("About")
        _append(sheet, ["field", "value"])
        for cell in sheet[1]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
        rows = [
            ("title", snapshot["title"]),
            ("tenant", snapshot["tenant"]["name"]),
            ("assignment", snapshot["assignment"]["title"]),
            ("assignment_slug", snapshot["assignment"]["slug"]),
            ("generated_at", snapshot["generated_at"]),
            ("schema_version", snapshot["schema_version"]),
            ("redacted", "yes" if snapshot["redacted"] else "no"),
            ("learners", len(snapshot["rows"])),
            ("criteria", len(snapshot["criteria"])),
        ]
        for name, value in rows:
            _append(sheet, [name, value])
        sheet.column_dimensions["A"].width = 20
        sheet.column_dimensions["B"].width = 52

    def _cell(self, value):
        if isinstance(value, bool):
            return "yes" if value else ""
        if isinstance(value, int | float) or value is None:
            return value
        return str(value)

    def _finish(self, sheet, headers: list[str], *, freeze: str) -> None:
        sheet.freeze_panes = freeze
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(sheet.max_row, 1)}"
        for index, name in enumerate(headers, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = WIDTHS.get(
                name, DEFAULT_WIDTH
            )

    def _number_formats(self, sheet, headers: list[str]) -> None:
        formats = {
            "points": "0.0",
            "max_points": "0.0",
            "percentage": "0.0",
            "confidence": "0.0%",
            "interval_low": "0.0",
            "interval_high": "0.0",
        }
        for index, name in enumerate(headers, start=1):
            suffix = name.split(".")[-1]
            fmt = formats.get(name) or formats.get(suffix)
            if suffix == "max":
                fmt = "0.0"
            if not fmt:
                continue
            letter = get_column_letter(index)
            for cell in sheet[letter][1:]:
                cell.number_format = fmt


_FORBIDDEN = str.maketrans({char: "-" for char in "[]:*?/\\"})


def _sheet_title(key: str) -> str:
    return ILLEGAL_CHARACTERS_RE.sub("-", f"C {key}").translate(_FORBIDDEN)[:31]
