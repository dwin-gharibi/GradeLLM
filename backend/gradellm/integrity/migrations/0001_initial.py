import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("evaluation", "0003_evaluationrun_cancel_requested_at_and_more"),
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ReviewFlag",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "category",
                    models.CharField(
                        choices=[
                            ("ai_authorship", "Likely model-written"),
                            ("plagiarism", "Matches another submission"),
                            ("manipulation", "Text aimed at the grader"),
                            ("sandbox", "Suspicious runtime behaviour"),
                            ("other", "Other"),
                        ],
                        db_index=True,
                        max_length=32,
                    ),
                ),
                ("key", models.CharField(db_index=True, max_length=128)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("open", "Awaiting review"),
                            ("upheld", "Upheld"),
                            ("cleared", "Cleared"),
                            ("dismissed", "Dismissed as noise"),
                        ],
                        db_index=True,
                        default="open",
                        max_length=16,
                    ),
                ),
                ("score", models.FloatField(default=0.0)),
                ("severity", models.CharField(default="medium", max_length=16)),
                ("summary", models.TextField(blank=True)),
                ("signals", models.JSONField(blank=True, default=list)),
                ("locator", models.JSONField(blank=True, default=dict)),
                ("blocks_release", models.BooleanField(default=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("resolution_note", models.TextField(blank=True)),
                (
                    "reviewer",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="review_flags",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="review_flags",
                        to="evaluation.evaluationrun",
                    ),
                ),
                (
                    "submission",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="review_flags",
                        to="submissions.submission",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "ordering": ("-score", "-created_at"),
                "indexes": [
                    models.Index(
                        fields=["tenant", "state", "-created_at"],
                        name="integrity_r_tenant__284f47_idx",
                    ),
                    models.Index(
                        fields=["tenant", "category", "state"],
                        name="integrity_r_tenant__396140_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("run", "key", "locator"),
                        name="uniq_review_flag_per_run_key",
                    )
                ],
            },
        ),
    ]
