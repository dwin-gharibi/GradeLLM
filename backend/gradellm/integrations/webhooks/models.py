from __future__ import annotations

from django.db import models

from gradellm.core.models import TenantBaseModel


class WebhookDelivery(TenantBaseModel):
    class Status(models.TextChoices):
        PROCESSING = "processing", "Processing"
        ACCEPTED = "accepted", "Accepted"
        DUPLICATE = "duplicate", "Duplicate"
        REJECTED = "rejected", "Rejected"
        RATE_LIMITED = "rate_limited", "Rate limited"
        FAILED = "failed", "Failed"

    connection = models.ForeignKey(
        "integrations.Connection",
        on_delete=models.CASCADE,
        related_name="webhook_deliveries",
    )
    connector = models.CharField(max_length=64, db_index=True)

    idempotency_key = models.CharField(max_length=128, db_index=True)
    event = models.CharField(max_length=96, blank=True)

    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PROCESSING, db_index=True
    )
    reason_code = models.CharField(max_length=48, blank=True)
    reason = models.CharField(max_length=255, blank=True)

    http_status = models.PositiveSmallIntegerField(default=200)
    signature_scheme = models.CharField(max_length=32, blank=True)

    body_bytes = models.PositiveIntegerField(default=0)
    body_sha256 = models.CharField(max_length=64, blank=True)

    ingested = models.PositiveIntegerField(default=0)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = "integrations"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("connection", "idempotency_key"),
                condition=models.Q(status__in=("processing", "accepted")),
                name="uniq_webhook_delivery_in_flight",
            )
        ]
        indexes = [
            models.Index(fields=("connection", "-created_at")),
            models.Index(fields=("status", "-created_at")),
        ]

    def __str__(self) -> str:
        return f"{self.connector} {self.status} {self.idempotency_key[:32]}"


WEBHOOK_DELIVERY_STATUS_CHOICES = WebhookDelivery.Status.choices

__all__ = ["WEBHOOK_DELIVERY_STATUS_CHOICES", "WebhookDelivery"]
