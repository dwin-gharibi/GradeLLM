from __future__ import annotations

import csv
import io
import json

from gradellm.exports.base import BaseExporter, ExportScope, register_exporter
from gradellm.exports.formats.spreadsheet import csv_text
from gradellm.exports.snapshot import EVIDENCE_COLUMNS


def _csv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if isinstance(value, str):
        return csv_text(value)
    return str(value)


@register_exporter
class EvidenceJsonExporter(BaseExporter):
    name = "evidence.json"
    title = "Evidence trail (JSON)"
    scope = ExportScope.EVIDENCE
    extension = "json"
    media_type = "application/json"
    inline = True

    def render(self, snapshot: dict) -> bytes:
        return json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")


@register_exporter
class EvidenceJsonlExporter(BaseExporter):
    name = "evidence.jsonl"
    title = "Evidence trail (JSON Lines)"
    scope = ExportScope.EVIDENCE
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
                    "run": snapshot["run"],
                    "learner": snapshot["learner"],
                    "columns": snapshot["columns"],
                },
                ensure_ascii=False,
            )
        ]
        lines.extend(
            json.dumps({"record": "evidence", **row}, ensure_ascii=False)
            for row in snapshot["rows"]
        )
        lines.extend(
            json.dumps({"record": "link", **link}, ensure_ascii=False)
            for link in snapshot["links"]
        )
        return ("\n".join(lines) + "\n").encode("utf-8")


@register_exporter
class EvidenceCsvExporter(BaseExporter):
    name = "evidence.csv"
    title = "Evidence trail (CSV)"
    scope = ExportScope.EVIDENCE
    extension = "csv"
    media_type = "text/csv; charset=utf-8"

    def render(self, snapshot: dict) -> bytes:
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow(EVIDENCE_COLUMNS)
        for row in snapshot["rows"]:
            writer.writerow([_csv_cell(row.get(column)) for column in EVIDENCE_COLUMNS])
        return buffer.getvalue().encode("utf-8")
