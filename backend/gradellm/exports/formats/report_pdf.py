from __future__ import annotations

from gradellm.exports.base import BaseExporter, ExportScope, register_exporter
from gradellm.exports.fonts import BOLD_NAME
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
from gradellm.exports.pdf import (
    BODY,
    CITATION,
    H1,
    H2,
    H3,
    MUTED,
    NEGATIVE,
    POSITIVE,
    SMALL,
    WARNING,
    Column,
    Document,
    DocumentMeta,
    TextStyle,
)

HEADLINE = TextStyle(font=BOLD_NAME, size=22, leading=27, space_after=0)
VERDICT_PASS = TextStyle(font=BOLD_NAME, size=11, leading=15, colour=POSITIVE)
VERDICT_FAIL = TextStyle(font=BOLD_NAME, size=11, leading=15, colour=NEGATIVE)
FLAG = TextStyle(font=BOLD_NAME, size=9, leading=13, colour=WARNING, space_after=4)


@register_exporter
class RunPdfExporter(BaseExporter):
    name = "run.pdf"
    title = "Report (PDF)"
    scope = ExportScope.RUN
    extension = "pdf"
    media_type = "application/pdf"
    inline = True

    def render(self, snapshot: dict) -> bytes:
        label = labels(snapshot["language"])
        document = Document(
            rtl=bool(snapshot["is_rtl"]),
            meta=DocumentMeta(
                title=f"{label['report_title']} — {snapshot['assignment']['title']}",
                author=snapshot["tenant"]["name"],
                subject=(
                    f"{snapshot['rubric']['slug']}@{snapshot['rubric']['version']} · "
                    f"run {snapshot['run']['id']}"
                ),
                footer=(
                    f"{label['run_id']} {snapshot['run']['id'][:8]} · "
                    f"{snapshot['generated_at'][:19]}"
                ),
                keywords=["gradellm", "evaluation", snapshot["assignment"]["slug"]],
            ),
        )

        self._title_block(document, snapshot, label)
        self._grade_block(document, snapshot, label)
        self._criteria_block(document, snapshot, label)
        self._feedback_block(document, snapshot, label)
        self._overrides_block(document, snapshot, label)
        self._provenance_block(document, snapshot, label)
        return document.render()

    def _title_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        doc.paragraph(label["report_title"], H1)
        doc.paragraph(
            snapshot["assignment"]["title"], TextStyle(size=11.5, leading=15, colour=MUTED)
        )
        if snapshot["redacted"]:
            doc.paragraph(label["anonymised"], FLAG)
        doc.rule()

        submission = snapshot["submission"]
        submitted = submission["submitted_at"][:19] or "-"
        if submission["is_late"]:
            submitted = f"{submitted} ({label['late']})"
        doc.key_values(
            [
                (label["learner"], snapshot["learner"]["display_name"] or "-"),
                (
                    label["rubric"],
                    f"{snapshot['rubric']['title']} "
                    f"({snapshot['rubric']['slug']}@{snapshot['rubric']['version']})",
                ),
                (label["submitted"], submitted),
                (label["attempt"], str(submission["attempt"])),
            ]
        )

    def _grade_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        grade = snapshot["grade"]
        verdict_style = VERDICT_PASS if grade["passed"] else VERDICT_FAIL
        verdict = label["passed"] if grade["passed"] else label["failed"]
        letter = f" · {grade['letter']}" if grade["letter"] else ""

        doc.callout(
            [
                (
                    f"{label['grade']}: {points(grade['points'])} / "
                    f"{points(grade['max_points'], 0)}  "
                    f"({percentage_value(grade['percentage'])}{letter})",
                    HEADLINE,
                ),
                (f"{label['result']}: {verdict}", verdict_style),
                (
                    f"{label['confidence']}: {percent(grade['confidence'])}   ·   "
                    f"{label['interval']}: {points(grade['interval_low'])}"
                    f"–{points(grade['interval_high'])}",
                    SMALL,
                ),
            ]
        )

        if grade["needs_human_review"]:
            doc.paragraph(label["needs_review"], FLAG)
        if grade["review_reasons"]:
            doc.heading(label["review_reasons"], H3)
            for reason in grade["review_reasons"]:
                doc.paragraph(f"• {reason}", BODY)
        if grade["adjustments"]:
            doc.heading(label["adjustments"], H3)
            for adjustment in grade["adjustments"]:
                text = (
                    ", ".join(f"{key}: {value}" for key, value in adjustment.items())
                    if isinstance(adjustment, dict)
                    else str(adjustment)
                )
                doc.paragraph(f"• {text}", BODY)

    def _criteria_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        if not snapshot["criteria"]:
            return
        doc.heading(label["criteria"], H2)

        width = doc.content_width
        columns = [
            Column(label["criterion"], width * 0.40),
            Column(label["score"], width * 0.13, numeric=True),
            Column(label["max"], width * 0.11, numeric=True),
            Column(label["confidence"], width * 0.13, numeric=True),
            Column(label["disagreement"], width * 0.13, numeric=True),
            Column(label["review"], width * 0.10),
        ]
        rows = [
            [
                criterion["title"],
                points(criterion["points"]),
                points(criterion["max_points"], 0),
                percent(criterion["confidence"]),
                percent(criterion["disagreement"]),
                "!" if criterion["needs_review"] else "",
            ]
            for criterion in snapshot["criteria"]
        ]
        doc.table(columns, rows)

        for criterion in snapshot["criteria"]:
            lines = breakdown_lines(criterion.get("breakdown") or {})
            notes = breakdown_notes(criterion.get("breakdown") or {})
            if criterion["needs_review"] and criterion["review_reason"]:
                notes = [*notes, criterion["review_reason"]]
            if not (lines or notes):
                continue
            doc.heading(criterion["title"], H3)
            for line in lines:
                doc.paragraph(f"• {line}", SMALL)
            for note in notes:
                doc.paragraph(note, CITATION)

    def _feedback_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        doc.heading(label["feedback"], H2)
        if snapshot["feedback"]["summary"]:
            doc.paragraph(snapshot["feedback"]["summary"], BODY)

        groups = grouped_feedback(snapshot)
        if not groups:
            doc.paragraph(label["no_feedback"], SMALL)
            return

        for sentiment, items in groups:
            doc.heading(label[SENTIMENT_LABEL_KEY[sentiment]], H3)
            for item in items:
                prefix = f"{item['criterion_title']} — " if item["criterion_title"] else ""
                impact = item.get("points_impact") or 0
                suffix = f"  ({label['points_impact']} {impact:+.2f})" if impact else ""
                doc.paragraph(f"• {prefix}{item['body']}{suffix}", BODY)
                for citation in item["citations"]:
                    line = citation_line(citation)
                    doc.paragraph(f"{label['citations']}: {line}", CITATION)
                    if citation.get("summary"):
                        doc.paragraph(citation["summary"], CITATION)

    def _overrides_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        if not snapshot["overrides"]:
            return
        doc.heading(label["overrides"], H2)
        width = doc.content_width
        columns = [
            Column(label["criterion"], width * 0.22),
            Column(label["original"], width * 0.14, numeric=True),
            Column(label["revised"], width * 0.14, numeric=True),
            Column(label["reason"], width * 0.50),
        ]
        rows = [
            [
                override["criterion_key"] or "*",
                points(override["original_points"]),
                points(override["new_points"]),
                override["reason"] or "-",
            ]
            for override in snapshot["overrides"]
        ]
        doc.table(columns, rows)

    def _provenance_block(self, doc: Document, snapshot: dict, label: dict) -> None:
        doc.heading(label["provenance"], H2)
        run = snapshot["run"]
        fingerprint = snapshot["rubric"]["fingerprint"]
        doc.key_values(
            [
                (label["run_id"], f"{run['id']}  ({run['status']})"),
                (label["fingerprint"], fingerprint[:32] or "-"),
                (label["generated"], snapshot["generated_at"][:19]),
                ("schema", snapshot["schema_version"]),
            ]
        )
        assets = snapshot["submission"]["assets"]
        if assets:
            doc.heading(label["assets"], H3)
            for asset in assets:
                doc.paragraph(
                    f"• {asset['path']}  ({asset['kind']}, {asset['size_bytes']} B, "
                    f"sha256:{asset['content_hash'][:12]})",
                    SMALL,
                )
