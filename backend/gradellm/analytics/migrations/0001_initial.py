import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("submissions", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="CriterionRollup",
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
                ("criterion_key", models.CharField(db_index=True, max_length=128)),
                ("sample_size", models.PositiveIntegerField(default=0)),
                ("mean_ratio", models.FloatField(default=0.0)),
                ("median_ratio", models.FloatField(default=0.0)),
                ("stddev_ratio", models.FloatField(default=0.0)),
                ("mean_confidence", models.FloatField(default=0.0)),
                ("mean_disagreement", models.FloatField(default=0.0)),
                ("review_rate", models.FloatField(default=0.0)),
                ("common_violations", models.JSONField(blank=True, default=list)),
                ("computed_at", models.DateTimeField(auto_now=True)),
                (
                    "assignment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="rollups",
                        to="submissions.assignment",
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
                "ordering": ("assignment", "criterion_key"),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "assignment", "criterion_key"),
                        name="uniq_rollup_assignment_criterion",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="LearnerProgress",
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
                ("criterion_key", models.CharField(db_index=True, max_length=128)),
                ("samples", models.PositiveIntegerField(default=0)),
                ("first_ratio", models.FloatField(default=0.0)),
                ("latest_ratio", models.FloatField(default=0.0)),
                ("best_ratio", models.FloatField(default=0.0)),
                ("trend", models.FloatField(default=0.0)),
                ("history", models.JSONField(blank=True, default=list)),
                (
                    "learner",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="progress",
                        to="submissions.learner",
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
                "ordering": ("learner", "criterion_key"),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "learner", "criterion_key"),
                        name="uniq_progress_learner_criterion",
                    )
                ],
            },
        ),
    ]
