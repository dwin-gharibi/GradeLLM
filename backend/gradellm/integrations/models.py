from __future__ import annotations

from django.db import models

from gradellm.core.models import TenantBaseModel


class Connection(TenantBaseModel):
    connector = models.CharField(max_length=64, db_index=True)
    label = models.CharField(max_length=128)
    is_active = models.BooleanField(default=True)

    config = models.JSONField(default=dict, blank=True)
    credentials = models.JSONField(default=dict, blank=True)

    subscribed_events = models.JSONField(default=list, blank=True)

    assignment_map = models.JSONField(default=dict, blank=True)

    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)
    sync_state = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("connector", "label")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "connector", "label"),
                name="uniq_connection_tenant_connector_label",
            )
        ]

    def __str__(self) -> str:
        return f"{self.connector}:{self.label}"

    def safe_config(self) -> dict:
        from gradellm.integrations.base import connector_registry

        connector = connector_registry.try_get(self.connector)
        secret_keys = set(connector.secret_config) if connector else set()
        return {
            key: ("********" if key in secret_keys else value)
            for key, value in (self.config or {}).items()
        }


class SyncLog(TenantBaseModel):
    connection = models.ForeignKey(
        Connection, on_delete=models.CASCADE, related_name="sync_logs"
    )
    direction = models.CharField(
        max_length=16,
        choices=(("inbound", "Inbound"), ("outbound", "Outbound")),
    )
    event = models.CharField(max_length=64, blank=True)
    succeeded = models.BooleanField(default=True)
    items = models.PositiveIntegerField(default=0)
    detail = models.TextField(blank=True)
    duration_ms = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("connection", "-created_at"))]

    def __str__(self) -> str:
        return f"{self.connection} {self.direction} {'ok' if self.succeeded else 'failed'}"


from gradellm.integrations.webhooks.models import WebhookDelivery  # noqa: E402,F401
