from django.db import migrations, models

BATCH = 2000


def backfill_judge(apps, schema_editor):
    Evidence = apps.get_model("evidence", "Evidence")
    queryset = Evidence.objects.filter(kind="judgment", judge="").only("id", "value")

    pending = []
    for row in queryset.iterator(chunk_size=BATCH):
        name = (row.value or {}).get("judge")
        if not name:
            continue
        row.judge = str(name)[:128]
        pending.append(row)
        if len(pending) >= BATCH:
            Evidence.objects.bulk_update(pending, ["judge"])
            pending.clear()
    if pending:
        Evidence.objects.bulk_update(pending, ["judge"])


def unbackfill(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ("evaluation", "0001_initial"),
        ("evidence", "0001_initial"),
        ("rubrics", "0001_initial"),
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="evidence",
            name="judge",
            field=models.CharField(blank=True, db_index=True, max_length=128),
        ),
        migrations.RunPython(backfill_judge, unbackfill),
        migrations.AddIndex(
            model_name="evidence",
            index=models.Index(
                condition=models.Q(("kind", "judgment")),
                fields=["tenant", "judge", "criterion"],
                name="evidence_judge_criterion_idx",
            ),
        ),
    ]
