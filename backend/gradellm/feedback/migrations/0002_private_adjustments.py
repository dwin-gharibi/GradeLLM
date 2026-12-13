from django.db import migrations


def remove_private_adjustments(apps, schema_editor):
    alias = schema_editor.connection.alias
    overrides = apps.get_model("scoring", "ScoreOverride").objects.using(alias)
    reports = apps.get_model("feedback", "FeedbackReport").objects.using(alias)
    reviewed = reports.filter(run_id__in=overrides.values("run_id")).order_by()
    marker = "\n\nAdjustment applied - "
    for report in reviewed.only("summary", "body", "updated_at").iterator(chunk_size=200):
        body = report.body or {}
        adjustments = body.get("adjustments") or []
        public = [
            a for a in adjustments if (a.get("type") or a.get("kind")) != "human_override"
        ]
        prefix, separator, _ = report.summary.partition(marker)
        summary = report.summary
        if separator:
            summary = prefix + "".join(
                f"{marker}{a.get('reason', a.get('type'))}." for a in public
            )
        if adjustments != public or summary != report.summary:
            reports.filter(pk=report.pk, updated_at=report.updated_at).update(
                summary=summary, body={**body, "adjustments": public}
            )


class Migration(migrations.Migration):
    dependencies = [("feedback", "0001_initial"), ("scoring", "0001_initial")]
    operations = [migrations.RunPython(remove_private_adjustments, migrations.RunPython.noop)]
