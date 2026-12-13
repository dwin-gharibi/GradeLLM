from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('evaluation', '0003_evaluationrun_cancel_requested_at_and_more'),
        ('rubrics', '0001_initial'),
        ('submissions', '0001_initial'),
        ('tenancy', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='evaluationrun',
            name='pending_followup',
            field=models.CharField(blank=True, max_length=32, null=True),
        ),
        migrations.AddIndex(
            model_name='evaluationrun',
            index=models.Index(condition=models.Q(('pending_followup__isnull', False)), fields=['created_at'], name='run_pending_followup_idx'),
        ),
    ]
