from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("evidence", "0003_alter_evidence_options"),
    ]

    operations = [
        migrations.AddField(
            model_name="evidence",
            name="cache_hit",
            field=models.BooleanField(default=False),
        ),
    ]
