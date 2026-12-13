import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("evaluation", "0001_initial"),
        ("rubrics", "0001_initial"),
        ("tenancy", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Grade",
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
                ("total_points", models.FloatField(default=0.0)),
                ("max_points", models.FloatField(default=0.0)),
                ("percentage", models.FloatField(default=0.0)),
                ("letter", models.CharField(blank=True, max_length=8)),
                ("passed", models.BooleanField(default=False)),
                ("confidence", models.FloatField(default=0.0)),
                ("interval_low", models.FloatField(default=0.0)),
                ("interval_high", models.FloatField(default=0.0)),
                (
                    "needs_human_review",
                    models.BooleanField(db_index=True, default=False),
                ),
                ("review_reasons", models.JSONField(blank=True, default=list)),
                ("adjustments", models.JSONField(blank=True, default=list)),
                ("released_at", models.DateTimeField(blank=True, null=True)),
                (
                    "run",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="grade",
                        to="evaluation.evaluationrun",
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
                "ordering": ("-created_at",),
            },
        ),
        migrations.CreateModel(
            name="ScoreOverride",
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
                ("original_points", models.FloatField()),
                ("new_points", models.FloatField()),
                ("reason", models.TextField(blank=True)),
                ("use_for_calibration", models.BooleanField(default=True)),
                (
                    "criterion",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="overrides",
                        to="rubrics.criterion",
                    ),
                ),
                (
                    "reviewer",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="score_overrides",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="overrides",
                        to="evaluation.evaluationrun",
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
                "ordering": ("-created_at",),
            },
        ),
        migrations.CreateModel(
            name="CriterionScore",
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
                ("ratio", models.FloatField(default=0.0)),
                ("points", models.FloatField(default=0.0)),
                ("max_points", models.FloatField(default=0.0)),
                ("confidence", models.FloatField(default=0.0)),
                ("interval", models.FloatField(default=0.0)),
                ("disagreement", models.FloatField(default=0.0)),
                ("penalty_applied", models.FloatField(default=0.0)),
                ("bonus_applied", models.FloatField(default=0.0)),
                ("breakdown", models.JSONField(blank=True, default=dict)),
                ("evidence_ids", models.JSONField(blank=True, default=list)),
                ("needs_review", models.BooleanField(default=False)),
                ("review_reason", models.CharField(blank=True, max_length=255)),
                (
                    "criterion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="scores",
                        to="rubrics.criterion",
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="criterion_scores",
                        to="evaluation.evaluationrun",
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
                "ordering": ("criterion__order",),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("run", "criterion"), name="uniq_criterion_score_run"
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="JudgeReliability",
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
                ("judge", models.CharField(db_index=True, max_length=128)),
                ("model_id", models.CharField(blank=True, max_length=128)),
                (
                    "criterion_key",
                    models.CharField(blank=True, db_index=True, max_length=128),
                ),
                ("samples", models.PositiveIntegerField(default=0)),
                ("bias", models.FloatField(default=0.0)),
                ("mean_absolute_error", models.FloatField(default=0.0)),
                ("reliability", models.FloatField(default=0.7)),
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
                "verbose_name_plural": "judge reliabilities",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "judge", "model_id", "criterion_key"),
                        name="uniq_judge_reliability",
                    )
                ],
            },
        ),
    ]
