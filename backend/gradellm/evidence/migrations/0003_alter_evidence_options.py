from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("evidence", "0002_evidence_judge_evidence_evidence_judge_criterion_idx"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="evidence",
            options={
                "ordering": ("created_at", "key", "id"),
                "verbose_name_plural": "evidence",
            },
        ),
    ]
