from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("evaluation", "0001_initial"),
        ("rubrics", "0001_initial"),
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="evaluationrun",
            options={"ordering": ("-created_at", "-id")},
        ),
        migrations.AddIndex(
            model_name="evaluationrun",
            index=models.Index(
                fields=["tenant", "-created_at", "-id"], name="run_tenant_recent_idx"
            ),
        ),
    ]
