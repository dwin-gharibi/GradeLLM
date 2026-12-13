import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("integrations", "0001_initial"),
        ("tenancy", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="WebhookDelivery",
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
                ("connector", models.CharField(db_index=True, max_length=64)),
                ("idempotency_key", models.CharField(db_index=True, max_length=128)),
                ("event", models.CharField(blank=True, max_length=96)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("processing", "Processing"),
                            ("accepted", "Accepted"),
                            ("duplicate", "Duplicate"),
                            ("rejected", "Rejected"),
                            ("rate_limited", "Rate limited"),
                            ("failed", "Failed"),
                        ],
                        db_index=True,
                        default="processing",
                        max_length=16,
                    ),
                ),
                ("reason_code", models.CharField(blank=True, max_length=48)),
                ("reason", models.CharField(blank=True, max_length=255)),
                ("http_status", models.PositiveSmallIntegerField(default=200)),
                ("signature_scheme", models.CharField(blank=True, max_length=32)),
                ("body_bytes", models.PositiveIntegerField(default=0)),
                ("body_sha256", models.CharField(blank=True, max_length=64)),
                ("ingested", models.PositiveIntegerField(default=0)),
                ("duration_ms", models.PositiveIntegerField(default=0)),
                (
                    "connection",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="webhook_deliveries",
                        to="integrations.connection",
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
                "indexes": [
                    models.Index(
                        fields=["connection", "-created_at"],
                        name="integration_connect_bdf468_idx",
                    ),
                    models.Index(
                        fields=["status", "-created_at"],
                        name="integration_status_01df44_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=models.Q(("status__in", ("processing", "accepted"))),
                        fields=("connection", "idempotency_key"),
                        name="uniq_webhook_delivery_in_flight",
                    )
                ],
            },
        ),
    ]
