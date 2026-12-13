import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Rubric",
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
                ("slug", models.SlugField(max_length=128)),
                ("version", models.PositiveIntegerField(default=1)),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                ("is_locked", models.BooleanField(default=False)),
                ("is_default", models.BooleanField(default=False)),
                ("total_points", models.FloatField(default=100.0)),
                ("pass_threshold", models.FloatField(default=0.6)),
                (
                    "judge_mode",
                    models.CharField(
                        choices=[
                            ("strict", "Strict"),
                            ("balanced", "Balanced"),
                            ("educational", "Educational"),
                            ("industry", "Industry"),
                            ("exam", "Exam"),
                            ("recruiter", "Recruiter"),
                        ],
                        default="balanced",
                        max_length=32,
                    ),
                ),
                (
                    "voting_strategy",
                    models.CharField(
                        choices=[
                            ("mean", "Mean"),
                            ("median", "Median"),
                            ("majority", "Majority vote"),
                            ("weighted", "Weighted by judge reliability"),
                            (
                                "confidence_weighted",
                                "Weighted by self-reported confidence",
                            ),
                            ("trimmed_mean", "Trimmed mean (drop outliers)"),
                        ],
                        default="weighted",
                        max_length=32,
                    ),
                ),
                ("review_confidence_threshold", models.FloatField(default=0.6)),
                ("review_disagreement_threshold", models.FloatField(default=0.25)),
                ("grade_bands", models.JSONField(blank=True, default=list)),
                (
                    "fingerprint",
                    models.CharField(blank=True, db_index=True, max_length=64),
                ),
                ("metadata", models.JSONField(blank=True, default=dict)),
                (
                    "parent",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="versions",
                        to="rubrics.rubric",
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
                "ordering": ("slug", "-version"),
            },
        ),
        migrations.CreateModel(
            name="Criterion",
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
                ("key", models.SlugField(max_length=128)),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True)),
                ("weight", models.FloatField(default=10.0)),
                ("order", models.PositiveIntegerField(default=0)),
                ("applies_to_kinds", models.JSONField(blank=True, default=list)),
                ("modality_weights", models.JSONField(blank=True, default=dict)),
                ("judge_prompt", models.TextField(blank=True)),
                ("score_anchors", models.JSONField(blank=True, default=list)),
                ("is_critical", models.BooleanField(default=False)),
                ("is_optional", models.BooleanField(default=False)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                (
                    "parent",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="children",
                        to="rubrics.criterion",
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
                (
                    "rubric",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="criteria",
                        to="rubrics.rubric",
                    ),
                ),
            ],
            options={
                "verbose_name_plural": "criteria",
                "ordering": ("order", "key"),
            },
        ),
        migrations.CreateModel(
            name="Check",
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
                ("key", models.SlugField(max_length=128)),
                (
                    "check_type",
                    models.CharField(
                        choices=[
                            ("rule", "Rule"),
                            ("judge", "LLM judge"),
                            ("worker", "Worker"),
                            ("metric", "Metric threshold"),
                        ],
                        max_length=16,
                    ),
                ),
                ("title", models.CharField(blank=True, max_length=255)),
                ("config", models.JSONField(blank=True, default=dict)),
                ("weight", models.FloatField(default=1.0)),
                ("penalty", models.FloatField(default=0.0)),
                ("bonus", models.FloatField(default=0.0)),
                ("is_blocking", models.BooleanField(default=False)),
                ("order", models.PositiveIntegerField(default=0)),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="%(app_label)s_%(class)s_set",
                        to="tenancy.tenant",
                    ),
                ),
                (
                    "criterion",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="checks",
                        to="rubrics.criterion",
                    ),
                ),
            ],
            options={
                "ordering": ("order", "key"),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("criterion", "key"), name="uniq_check_criterion_key"
                    )
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="rubric",
            constraint=models.UniqueConstraint(
                fields=("tenant", "slug", "version"), name="uniq_rubric_slug_version"
            ),
        ),
        migrations.AddConstraint(
            model_name="criterion",
            constraint=models.UniqueConstraint(
                fields=("rubric", "key"), name="uniq_criterion_rubric_key"
            ),
        ),
    ]
