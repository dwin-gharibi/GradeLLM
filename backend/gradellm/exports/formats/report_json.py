from __future__ import annotations

import json

from gradellm.exports.base import BaseExporter, ExportScope, register_exporter


@register_exporter
class RunJsonExporter(BaseExporter):
    name = "run.json"
    title = "Report (JSON)"
    scope = ExportScope.RUN
    extension = "json"
    media_type = "application/json"
    inline = True

    def render(self, snapshot: dict) -> bytes:
        return json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8")
