from copy import deepcopy
from itertools import groupby
from operator import itemgetter

from django.db import migrations


def _status(value):
    if not isinstance(value, dict):
        return None
    if not value.get("hidden") and ("stdout" in value or "stderr" in value):
        return None
    state = "skipped" if value.get("skipped") else "passed" if value.get("passed") else "failed"
    return f"Hidden test {state}."


def _clean_item(item, hidden):
    if not isinstance(item, dict):
        return
    for citation in item.get("citations") or []:
        if not isinstance(citation, dict):
            continue
        status = hidden.get(str(citation.get("id")))
        if status:
            if item.get("body") == citation.get("summary"):
                item["body"] = status
            citation["summary"] = status


def _clean_breakdown(breakdown, replacements):
    if not isinstance(breakdown, dict):
        return

    def clean(details, key):
        if isinstance(details, dict) and isinstance(details.get(key), list):
            details[key] = [
                replacements.get(s, s) if isinstance(s, str) else s for s in details[key]
            ]

    clean(breakdown, "errors")
    for entry in breakdown.get("modalities") or []:
        if isinstance(entry, dict):
            clean(entry.get("detail"), "top_violations")


def _clean_report(report, hidden, replacements):
    body = deepcopy(report.body)
    summary = report.summary
    prefixes = {"strengths": "Strongest points: ", "weaknesses": "Most costly issues: "}
    for section in ("strengths", "weaknesses", "suggestions", "notes"):
        entries = body.get(section)
        if not isinstance(entries, list):
            continue
        before = [entry.get("body") for entry in entries[:3] if isinstance(entry, dict)]
        for entry in entries:
            _clean_item(entry, hidden)
        if section in prefixes and before and all(isinstance(s, str) for s in before):
            after = [entry["body"] for entry in entries[:3] if isinstance(entry, dict)]
            if before != after:
                prefix = prefixes[section]
                summary = summary.replace(
                    prefix + "; ".join(before), prefix + "; ".join(after), 1
                )
    for criterion in body.get("criteria") or []:
        if isinstance(criterion, dict):
            _clean_breakdown(criterion.get("breakdown"), replacements)
    return summary, body


def _update(rows, row, **changes):
    if any(getattr(row, field) != value for field, value in changes.items()):
        rows.filter(pk=row.pk, updated_at=row.updated_at).update(**changes)


def sanitize_hidden_feedback(apps, schema_editor):
    alias = schema_editor.connection.alias
    evidence = apps.get_model("evidence", "Evidence").objects.using(alias)
    items = apps.get_model("feedback", "FeedbackItem").objects.using(alias)
    reports = apps.get_model("feedback", "FeedbackReport").objects.using(alias)
    scores = apps.get_model("scoring", "CriterionScore").objects.using(alias)
    cases = (
        evidence.filter(key__startswith="tests.defined.case.")
        .exclude(
            summary__in=[
                "",
                "Hidden test passed.",
                "Hidden test failed.",
                "Hidden test skipped.",
            ]
        )
        .order_by("run_id")
        .values_list("run_id", "pk", "value", "summary")
    )
    for run_id, rows in groupby(cases.iterator(chunk_size=200), key=itemgetter(0)):
        hidden, replacements = {}, {}
        for _, pk, value, summary in rows:
            status = _status(value or {})
            if status:
                hidden[str(pk)] = status
                replacements[summary] = status
        if not hidden:
            continue

        for item in items.filter(run_id=run_id).order_by().iterator(chunk_size=100):
            cleaned = {"body": item.body, "citations": deepcopy(item.citations)}
            _clean_item(cleaned, hidden)
            _update(items, item, **cleaned)
        for score in scores.filter(run_id=run_id).order_by().iterator(chunk_size=100):
            breakdown = deepcopy(score.breakdown)
            _clean_breakdown(breakdown, replacements)
            _update(scores, score, breakdown=breakdown)
        for report in reports.filter(run_id=run_id):
            summary, body = _clean_report(report, hidden, replacements)
            _update(reports, report, summary=summary, body=body)


class Migration(migrations.Migration):
    dependencies = [
        ("feedback", "0002_private_adjustments"),
        ("evidence", "0004_evidence_cache_hit"),
    ]
    operations = [migrations.RunPython(sanitize_hidden_feedback, migrations.RunPython.noop)]
