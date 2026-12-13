from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("graders", "0002_workspace_extension")]

    operations = [
        migrations.AddField(
            model_name="graderprofile",
            name="harness",
            field=models.CharField(
                choices=[("standard", "Standard"), ("focused", "Focused")],
                default="standard",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="graderprofile",
            name="sandbox_mode",
            field=models.CharField(
                choices=[
                    ("shared", "Shared"),
                    ("isolated", "Isolated"),
                    ("read_only", "Read only"),
                ],
                default="shared",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="graderprofile",
            name="tool_allowlist",
            field=models.JSONField(blank=True, default=None, null=True),
        ),
    ]
