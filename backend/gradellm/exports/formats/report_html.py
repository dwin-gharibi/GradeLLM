from __future__ import annotations

from html import escape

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

STYLE = """
:root {
  --ink: #1b1f24; --muted: #5c6773; --accent: #1f4e79; --rule: #d6dde5;
  --band: #eef2f7; --good: #1e7b4f; --bad: #b3261e; --warn: #8a5a00;
}
* { box-sizing: border-box; }
body {
  margin: 0; padding: 2.5rem 1.25rem 4rem; color: var(--ink); background: #fff;
  font-family: "Vazirmatn", "Segoe UI", "Noto Sans", system-ui, sans-serif;
  font-size: 15px; line-height: 1.65;
}
main { max-width: 52rem; margin: 0 auto; }
h1 { font-size: 1.7rem; margin: 0 0 .25rem; }
h2 { font-size: 1.1rem; color: var(--accent); margin: 2.2rem 0 .6rem;
     border-bottom: 1px solid var(--rule); padding-bottom: .3rem; }
h3 { font-size: .95rem; margin: 1.4rem 0 .4rem; }
p, li { unicode-bidi: plaintext; }
.meta { color: var(--muted); font-size: .85rem; margin: 0 0 1.5rem; }
.meta dl { display: grid; grid-template-columns: auto 1fr; gap: .15rem 1rem; margin: .5rem 0 0; }
.meta dt { color: var(--muted); }
.meta dd { margin: 0; color: var(--ink); }
.grade { background: var(--band); border: 1px solid var(--rule); border-radius: 8px;
         padding: 1rem 1.25rem; margin: 1rem 0 .5rem; }
.grade .headline { font-size: 1.8rem; font-weight: 700; }
.grade .headline .max { color: var(--muted); font-weight: 400; font-size: 1.1rem; }
.pass { color: var(--good); } .fail { color: var(--bad); }
.flag { color: var(--warn); font-weight: 600; }
.bars { list-style: none; padding: 0; margin: .75rem 0 0; font-size: .85rem; }
table { border-collapse: collapse; width: 100%; font-size: .88rem; margin: .5rem 0 1rem; }
th, td { border-bottom: 1px solid var(--rule); padding: .45rem .6rem; text-align: start; }
th { background: var(--band); font-weight: 600; }
td.num, th.num { text-align: end; font-variant-numeric: tabular-nums; }
.meter { display: block; height: 5px; background: var(--rule); border-radius: 3px; }
.meter > span { display: block; height: 100%; background: var(--accent); border-radius: 3px; }
.item { margin: 0 0 .9rem; }
.item .impact { color: var(--muted); font-size: .8rem; }
.citations { list-style: none; margin: .25rem 0 0; padding-inline-start: 1rem;
             border-inline-start: 2px solid var(--rule); }
.citations li { color: var(--muted); font-size: .8rem; }
.citations code { font-family: ui-monospace, "SFMono-Regular", Menlo, monospace; }
.redacted { background: #fff6e5; border: 1px solid #e6c98a; border-radius: 6px;
            padding: .5rem .75rem; font-size: .85rem; margin: 0 0 1rem; }
footer { margin-top: 2.5rem; padding-top: .75rem; border-top: 1px solid var(--rule);
         color: var(--muted); font-size: .78rem; }
footer code { word-break: break-all; }
@media print { body { padding: 0; font-size: 11pt; } h2 { break-after: avoid; } }
"""


def _e(value: object) -> str:
    return escape(str(value if value is not None else ""), quote=True)


@register_exporter
class RunHtmlExporter(BaseExporter):
    name = "run.html"
    title = "Report (HTML)"
    scope = ExportScope.RUN
    extension = "html"
    media_type = "text/html; charset=utf-8"

    def render(self, snapshot: dict) -> bytes:
        label = labels(snapshot["language"])
        direction = "rtl" if snapshot["is_rtl"] else "ltr"
        title = f"{label['report_title']} — {snapshot['assignment']['title']}"

        parts = [
            "<!doctype html>",
            f'<html lang="{_e(snapshot["language"])}" dir="{direction}">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            f"<title>{_e(title)}</title>",
            f'<meta name="generator" content="GradeLLM {snapshot["schema_version"]}">',
            f"<style>{STYLE}</style>",
            "</head>",
            "<body><main>",
            f"<h1>{_e(label['report_title'])}</h1>",
        ]
        parts.extend(self._header(snapshot, label))
        parts.extend(self._grade(snapshot, label))
        parts.extend(self._criteria(snapshot, label))
        parts.extend(self._feedback(snapshot, label))
        parts.extend(self._overrides(snapshot, label))
        parts.extend(self._footer(snapshot, label))
        parts.append("</main></body></html>")
        return "\n".join(parts).encode("utf-8")

    def _header(self, snapshot: dict, label: dict) -> list[str]:
        submission = snapshot["submission"]
        late = (
            f" <span class=\"flag\">({_e(label['late'])})</span>"
            if submission["is_late"]
            else ""
        )
        rows = [
            (label["assignment"], _e(snapshot["assignment"]["title"])),
            (label["learner"], _e(snapshot["learner"]["display_name"] or "-")),
            (
                label["rubric"],
                f"{_e(snapshot['rubric']['title'])} "
                f"({_e(snapshot['rubric']['slug'])}@{snapshot['rubric']['version']})",
            ),
            (
                label["submitted"],
                f"{_e(submission['submitted_at'] or '-')}{late} · "
                f"{_e(label['attempt'])} {submission['attempt']}",
            ),
        ]
        out = ['<div class="meta"><dl>']
        for name, value in rows:
            out.append(f"<dt>{_e(name)}</dt><dd>{value}</dd>")
        out.append("</dl></div>")
        if snapshot["redacted"]:
            out.append(f'<p class="redacted">{_e(label["anonymised"])}</p>')
        return out

    def _grade(self, snapshot: dict, label: dict) -> list[str]:
        grade = snapshot["grade"]
        verdict = label["passed"] if grade["passed"] else label["failed"]
        css = "pass" if grade["passed"] else "fail"
        out = [
            f"<h2>{_e(label['grade'])}</h2>",
            '<div class="grade">',
            f'<div class="headline">{_e(points(grade["points"]))}'
            f'<span class="max"> / {_e(points(grade["max_points"], 0))}</span> '
            f'<span class="{css}">{_e(verdict)}</span></div>',
            f"<div>{_e(percentage_value(grade['percentage']))}"
            + (f" · {_e(grade['letter'])}" if grade["letter"] else "")
            + "</div>",
            '<ul class="bars">',
            f"<li>{_e(label['confidence'])}: {_e(percent(grade['confidence']))}"
            f'<span class="meter"><span style="width:'
            f'{max(0.0, min(1.0, grade["confidence"])) * 100:.1f}%"></span></span></li>',
            f"<li>{_e(label['interval'])}: {_e(points(grade['interval_low']))}"
            f"–{_e(points(grade['interval_high']))}</li>",
            "</ul>",
        ]
        if grade["needs_human_review"]:
            out.append(f'<p class="flag">{_e(label["needs_review"])}</p>')
        out.append("</div>")

        if grade["review_reasons"]:
            out.append(f"<h3>{_e(label['review_reasons'])}</h3><ul>")
            out.extend(f"<li>{_e(reason)}</li>" for reason in grade["review_reasons"])
            out.append("</ul>")
        if grade["adjustments"]:
            out.append(f"<h3>{_e(label['adjustments'])}</h3><ul>")
            for adjustment in grade["adjustments"]:
                text = (
                    ", ".join(f"{key}: {value}" for key, value in adjustment.items())
                    if isinstance(adjustment, dict)
                    else str(adjustment)
                )
                out.append(f"<li>{_e(text)}</li>")
            out.append("</ul>")
        return out

    def _criteria(self, snapshot: dict, label: dict) -> list[str]:
        if not snapshot["criteria"]:
            return []
        out = [
            f"<h2>{_e(label['criteria'])}</h2>",
            "<table><thead><tr>",
            f"<th>{_e(label['criterion'])}</th>",
            f'<th class="num">{_e(label["score"])}</th>',
            f'<th class="num">{_e(label["max"])}</th>',
            f'<th class="num">{_e(label["confidence"])}</th>',
            f'<th class="num">{_e(label["disagreement"])}</th>',
            f"<th>{_e(label['review'])}</th>",
            "</tr></thead><tbody>",
        ]
        for criterion in snapshot["criteria"]:
            flag = f'<span class="flag">{_e(criterion["review_reason"] or "!")}</span>'
            out.append(
                "<tr>"
                f"<td>{_e(criterion['title'])}</td>"
                f'<td class="num">{_e(points(criterion["points"]))}</td>'
                f'<td class="num">{_e(points(criterion["max_points"], 0))}</td>'
                f'<td class="num">{_e(percent(criterion["confidence"]))}</td>'
                f'<td class="num">{_e(percent(criterion["disagreement"]))}</td>'
                f"<td>{flag if criterion['needs_review'] else ''}</td>"
                "</tr>"
            )
        out.append("</tbody></table>")

        for criterion in snapshot["criteria"]:
            lines = breakdown_lines(criterion.get("breakdown") or {})
            notes = breakdown_notes(criterion.get("breakdown") or {})
            if criterion["needs_review"] and criterion["review_reason"]:
                notes = [*notes, criterion["review_reason"]]
            if not (lines or notes):
                continue
            out.append(f'<div class="item"><strong>{_e(criterion["title"])}</strong>')
            out.append('<ul class="citations">')
            out.extend(f"<li>{_e(line)}</li>" for line in lines)
            out.extend(f"<li><em>{_e(note)}</em></li>" for note in notes)
            out.append("</ul></div>")
        return out

    def _feedback(self, snapshot: dict, label: dict) -> list[str]:
        out = [f"<h2>{_e(label['feedback'])}</h2>"]
        if snapshot["feedback"]["summary"]:
            out.append(f"<p>{_e(snapshot['feedback']['summary'])}</p>")

        groups = grouped_feedback(snapshot)
        if not groups:
            out.append(f"<p>{_e(label['no_feedback'])}</p>")
            return out

        for sentiment, items in groups:
            out.append(f"<h3>{_e(label[SENTIMENT_LABEL_KEY[sentiment]])}</h3>")
            for item in items:
                prefix = (
                    f"<strong>{_e(item['criterion_title'])}</strong> — "
                    if item["criterion_title"]
                    else ""
                )
                impact = item.get("points_impact") or 0
                suffix = (
                    f' <span class="impact">({label["points_impact"]} {impact:+.2f})</span>'
                    if impact
                    else ""
                )
                out.append(f'<div class="item"><p>{prefix}{_e(item["body"])}{suffix}</p>')
                if item["citations"]:
                    out.append('<ul class="citations">')
                    for citation in item["citations"]:
                        summary = (
                            f" — {_e(citation['summary'])}" if citation.get("summary") else ""
                        )
                        out.append(
                            f"<li><code>{_e(citation_line(citation))}</code>{summary}</li>"
                        )
                    out.append("</ul>")
                out.append("</div>")
        return out

    def _overrides(self, snapshot: dict, label: dict) -> list[str]:
        if not snapshot["overrides"]:
            return []
        out = [
            f"<h2>{_e(label['overrides'])}</h2>",
            "<table><thead><tr>",
            f"<th>{_e(label['criterion'])}</th>",
            f'<th class="num">{_e(label["original"])}</th>',
            f'<th class="num">{_e(label["revised"])}</th>',
            f"<th>{_e(label['reason'])}</th>",
            "</tr></thead><tbody>",
        ]
        for override in snapshot["overrides"]:
            out.append(
                "<tr>"
                f"<td>{_e(override['criterion_key'] or '*')}</td>"
                f'<td class="num">{_e(points(override["original_points"]))}</td>'
                f'<td class="num">{_e(points(override["new_points"]))}</td>'
                f"<td>{_e(override['reason'])}</td>"
                "</tr>"
            )
        out.append("</tbody></table>")
        return out

    def _footer(self, snapshot: dict, label: dict) -> list[str]:
        run = snapshot["run"]
        return [
            "<footer>",
            f"<div>{_e(label['run_id'])}: <code>{_e(run['id'])}</code> ({_e(run['status'])})</div>",
            f"<div>{_e(label['fingerprint'])}: "
            f"<code>{_e(snapshot['rubric']['fingerprint'])}</code></div>",
            f"<div>{_e(label['generated'])}: {_e(snapshot['generated_at'])} · "
            f"schema {_e(snapshot['schema_version'])}</div>",
            "</footer>",
        ]
