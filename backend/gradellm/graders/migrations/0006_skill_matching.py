from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("graders", "0005_sandbox_profiles")]

    operations = [
        migrations.AddField(
            model_name="workspaceextension",
            name="avoid_terms",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name="workspaceextension",
            name="match_mode",
            field=models.CharField(
                choices=[("substring", "Substring"), ("whole_word", "Whole word")],
                default="substring",
                max_length=12,
            ),
        ),
        migrations.AddField(
            model_name="workspaceextension",
            name="case_sensitive",
            field=models.BooleanField(default=False),
        ),
    ]
