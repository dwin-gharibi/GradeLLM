from __future__ import annotations

from gradellm.exports.base import BaseExporter, ExportScope, register_exporter
from gradellm.exports.formatting import (
    SENTIMENT_LABEL_KEY,
    breakdown_lines,
    breakdown_notes,
    citation_line,
    grouped_feedback,
    labels,
    percent,
    percentage_value,
    points,
)


def _cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


@register_exporter
class RunMarkdownExporter(BaseExporter):
    name = "run.markdown"
    title = "Report (Markdown)"
    scope = ExportScope.RUN
    extension = "md"
    media_type = "text/markdown; charset=utf-8"
    inline = True

    def render(self, snapshot: dict) -> bytes:
        label = labels(snapshot["language"])
        rtl = snapshot["is_rtl"]
        grade = snapshot["grade"]
        out: list[str] = []

        out.append("---")
        out.append(f"title: {label['report_title']}")
        out.append(f"lang: {snapshot['language']}")
        out.append(f"dir: {'rtl' if rtl else 'ltr'}")
        out.append(f"run: {snapshot['run']['id']}")
        out.append(f"generated: {snapshot['generated_at']}")
        out.append(f"redacted: {str(snapshot['redacted']).lower()}")
        out.append("---")
        out.append("")
        if rtl:
            out.append(f'<div dir="rtl" lang="{snapshot["language"]}" markdown="1">')
            out.append("")

        out.append(f"# {label['report_title']}")
        out.append("")
        out.append(f"**{label['assignment']}:** {snapshot['assignment']['title']}  ")
        out.append(f"**{label['learner']}:** {snapshot['learner']['display_name'] or '-'}  ")
        out.append(
            f"**{label['rubric']}:** {snapshot['rubric']['title']} "
            f"(`{snapshot['rubric']['slug']}@{snapshot['rubric']['version']}`)  "
        )
        submitted = snapshot["submission"]["submitted_at"] or "-"
        late = f" ({label['late']})" if snapshot["submission"]["is_late"] else ""
        out.append(
            f"**{label['submitted']}:** {submitted}{late} — "
            f"{label['attempt']} {snapshot['submission']['attempt']}"
        )
        if snapshot["redacted"]:
            out.append("")
            out.append(f"> {label['anonymised']}")
        out.append("")

        out.extend(self._grade_section(snapshot, label, grade))
        out.extend(self._criteria_section(snapshot, label))
        out.extend(self._feedback_section(snapshot, label))
        out.extend(self._overrides_section(snapshot, label))
        out.extend(self._provenance_section(snapshot, label))

        if rtl:
            out.append("</div>")
            out.append("")
        return "\n".join(out).encode("utf-8")

    def _grade_section(self, snapshot: dict, label: dict, grade: dict) -> list[str]:
        result = label["passed"] if grade["passed"] else label["failed"]
        out = [
            f"## {label['grade']}",
            "",
            f"**{points(grade['points'])} / {points(grade['max_points'], 0)}** "
            f"({percentage_value(grade['percentage'])}"
            + (f", {grade['letter']}" if grade["letter"] else "")
            + f") — {result}",
            "",
            f"- {label['confidence']}: {percent(grade['confidence'])}",
            f"- {label['interval']}: {points(grade['interval_low'])}"
            f"–{points(grade['interval_high'])}",
        ]
        if grade["needs_human_review"]:
            out.append(f"- {label['needs_review']}")
        out.append("")

        if grade["review_reasons"]:
            out.append(f"### {label['review_reasons']}")
            out.append("")
            out.extend(f"- {reason}" for reason in grade["review_reasons"])
            out.append("")
        if grade["adjustments"]:
            out.append(f"### {label['adjustments']}")
            out.append("")
            for adjustment in grade["adjustments"]:
                if isinstance(adjustment, dict):
                    out.append(
                        "- " + ", ".join(f"{key}: {value}" for key, value in adjustment.items())
                    )
                else:
                    out.append(f"- {adjustment}")
            out.append("")
        return out

    def _criteria_section(self, snapshot: dict, label: dict) -> list[str]:
        if not snapshot["criteria"]:
            return []
        out = [f"## {label['criteria']}", ""]
        out.append(
            f"| {label['criterion']} | {label['score']} | {label['max']} | "
            f"{label['confidence']} | {label['disagreement']} | {label['review']} |"
        )
        out.append("| --- | ---: | ---: | ---: | ---: | :---: |")
        for criterion in snapshot["criteria"]:
            out.append(
                f"| {_cell(criterion['title'])} | {points(criterion['points'])} | "
                f"{points(criterion['max_points'], 0)} | "
                f"{percent(criterion['confidence'])} | "
                f"{percent(criterion['disagreement'])} | "
                f"{'!' if criterion['needs_review'] else ''} |"
            )
        out.append("")

        for criterion in snapshot["criteria"]:
            lines = breakdown_lines(criterion.get("breakdown") or {})
            notes = breakdown_notes(criterion.get("breakdown") or {})
            if not (lines or notes):
                continue
            out.append(f"**{_cell(criterion['title'])}**")
            out.append("")
            out.extend(f"- {_cell(line)}" for line in lines)
            out.extend(f"- _{_cell(note)}_" for note in notes)
            if criterion["needs_review"] and criterion["review_reason"]:
                out.append(f"- _{_cell(criterion['review_reason'])}_")
            out.append("")
        return out

    def _feedback_section(self, snapshot: dict, label: dict) -> list[str]:
        out = [f"## {label['feedback']}", ""]
        summary = snapshot["feedback"]["summary"]
        if summary:
            out.append(summary)
            out.append("")

        groups = grouped_feedback(snapshot)
        if not groups:
            out.append(label["no_feedback"])
            out.append("")
            return out

        for sentiment, items in groups:
            out.append(f"### {label[SENTIMENT_LABEL_KEY[sentiment]]}")
            out.append("")
            for item in items:
                prefix = f"**{item['criterion_title']}** — " if item["criterion_title"] else ""
                impact = item.get("points_impact") or 0
                suffix = f" _({label['points_impact']} {impact:+.2f})_" if impact else ""
                out.append(f"- {prefix}{item['body']}{suffix}")
                for citation in item["citations"]:
                    out.append(f"  - _{label['citations']}:_ `{citation_line(citation)}`")
                    if citation.get("summary"):
                        out.append(f"    {citation['summary']}")
            out.append("")
        return out

    def _overrides_section(self, snapshot: dict, label: dict) -> list[str]:
        if not snapshot["overrides"]:
            return []
        out = [f"## {label['overrides']}", ""]
        for override in snapshot["overrides"]:
            out.append(
                f"- `{override['criterion_key'] or '*'}`: "
                f"{points(override['original_points'])} → {points(override['new_points'])} "
                f"({override['delta']:+.1f}) — {override['reason'] or '-'}"
            )
        out.append("")
        return out

    def _provenance_section(self, snapshot: dict, label: dict) -> list[str]:
        run = snapshot["run"]
        return [
            f"## {label['provenance']}",
            "",
            f"- {label['run_id']}: `{run['id']}` ({run['status']})",
            f"- {label['fingerprint']}: `{snapshot['rubric']['fingerprint']}`",
            f"- {label['generated']}: {snapshot['generated_at']}",
            f"- schema: {snapshot['schema_version']}",
            "",
        ]
