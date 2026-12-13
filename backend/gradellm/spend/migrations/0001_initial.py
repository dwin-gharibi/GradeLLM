import django.db.models.deletion
import django.utils.timezone
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ("evaluation", "0003_evaluationrun_cancel_requested_at_and_more"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="VirtualKey",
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
                    "max_budget_usd",
                    models.DecimalField(
                        blank=True, decimal_places=4, max_digits=12, null=True
                    ),
                ),
                (
                    "budget_window",
                    models.CharField(
                        choices=[
                            ("day", "Day"),
                            ("week", "Week"),
                            ("month", "Month"),
                            ("total", "Total"),
                        ],
                        default="day",
                        max_length=8,
                    ),
                ),
                ("allowed_model_groups", models.JSONField(blank=True, default=list)),
                ("rpm_limit", models.PositiveIntegerField(blank=True, null=True)),
                ("tpm_limit", models.PositiveIntegerField(blank=True, null=True)),
                ("owner", models.CharField(blank=True, max_length=255)),
                ("team", models.CharField(blank=True, max_length=128)),
                ("purpose", models.CharField(blank=True, max_length=255)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("disabled_at", models.DateTimeField(blank=True, null=True)),
                (
                    "api_key",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="virtual_key",
                        to="tenancy.apikey",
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
            name="SpendRecord",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("judge", models.CharField(blank=True, max_length=64)),
                ("model_group", models.CharField(blank=True, max_length=64)),
                ("model", models.CharField(blank=True, max_length=128)),
                ("prompt_tokens", models.PositiveIntegerField(default=0)),
                ("completion_tokens", models.PositiveIntegerField(default=0)),
                (
                    "cost_usd",
                    models.DecimalField(decimal_places=6, default=0, max_digits=12),
                ),
                ("latency_ms", models.PositiveIntegerField(default=0)),
                (
                    "outcome",
                    models.CharField(
                        choices=[
                            ("ok", "Completed"),
                            ("error", "Provider or parsing error"),
                            ("unavailable", "Provider unavailable or rate limited"),
                            ("refused", "Refused by a limit before the call"),
                        ],
                        default="ok",
                        max_length=16,
                    ),
                ),
                ("refusal_code", models.CharField(blank=True, max_length=32)),
                (
                    "created_at",
                    models.DateTimeField(
                        default=django.utils.timezone.now, editable=False
                    ),
                ),
                (
                    "run",
                    models.ForeignKey(
                        blank=True,
                        db_index=False,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="spend_records",
                        to="evaluation.evaluationrun",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        db_index=False,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="spend_records",
                        to="tenancy.tenant",
                    ),
                ),
                (
                    "virtual_key",
                    models.ForeignKey(
                        blank=True,
                        db_index=False,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="spend_records",
                        to="spend.virtualkey",
                    ),
                ),
            ],
            options={
                "ordering": ("-created_at", "-id"),
            },
        ),
        migrations.CreateModel(
            name="RunAttribution",
            fields=[
                (
                    "run",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        primary_key=True,
                        related_name="spend_attribution",
                        serialize=False,
                        to="evaluation.evaluationrun",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "virtual_key",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="attributed_runs",
                        to="spend.virtualkey",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="SpendCounter",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "scope",
                    models.CharField(
                        choices=[
                            ("key", "Virtual key"),
                            ("tenant", "Tenant"),
                            ("model_group", "Model group"),
                        ],
                        max_length=16,
                    ),
                ),
                ("subject", models.CharField(max_length=64)),
                (
                    "window",
                    models.CharField(
                        choices=[
                            ("day", "Day"),
                            ("week", "Week"),
                            ("month", "Month"),
                            ("total", "Total"),
                        ],
                        max_length=8,
                    ),
                ),
                ("window_start", models.DateTimeField()),
                (
                    "cost_usd",
                    models.DecimalField(decimal_places=6, default=0, max_digits=14),
                ),
                ("calls", models.BigIntegerField(default=0)),
                ("prompt_tokens", models.BigIntegerField(default=0)),
                ("completion_tokens", models.BigIntegerField(default=0)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("reconciled_at", models.DateTimeField(blank=True, null=True)),
                (
                    "last_drift_usd",
                    models.DecimalField(decimal_places=6, default=0, max_digits=14),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="spend_counters",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["window", "window_start"],
                        name="spend_spend_window_8cd8b5_idx",
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tenant", "scope", "subject", "window", "window_start"),
                        name="uniq_spend_counter_subject_window",
                    )
                ],
            },
        ),
        migrations.AddIndex(
            model_name="virtualkey",
            index=models.Index(
                fields=["tenant", "team"], name="spend_virtu_tenant__8b8e12_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="spendrecord",
            index=models.Index(
                fields=["virtual_key", "-created_at"], name="spend_key_window_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="spendrecord",
            index=models.Index(
                fields=["tenant", "model_group", "-created_at"],
                name="spend_model_window_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="spendrecord",
            index=models.Index(
                fields=["tenant", "-created_at", "-id"], name="spend_recent_idx"
            ),
        ),
    ]
