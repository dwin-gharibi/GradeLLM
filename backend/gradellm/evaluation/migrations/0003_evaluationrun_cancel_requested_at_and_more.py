from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("evaluation", "0002_alter_evaluationrun_options_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="evaluationrun",
            name="cancel_requested_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="evaluationrun",
            name="celery_task_id",
            field=models.CharField(blank=True, max_length=128),
        ),
    ]
