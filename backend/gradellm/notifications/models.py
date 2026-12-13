from __future__ import annotations

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from django.utils import timezone

from gradellm.core.models import TenantBaseModel, TenantScopedQuerySet
from gradellm.notifications.events import NotificationSeverity

STABLE_ORDER = ("-created_at", "-id")


class NotificationQuerySet(TenantScopedQuerySet):
    def unread(self) -> NotificationQuerySet:
        return self.filter(read_at__isnull=True)

    def visible_to(self, user) -> NotificationQuerySet:
        if getattr(user, "pk", None) is None:
            return self.filter(recipient__isnull=True)
        return self.filter(models.Q(recipient=user) | models.Q(recipient__isnull=True))


class Notification(TenantBaseModel):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )

    event_type = models.CharField(max_length=64, db_index=True)
    severity = models.CharField(
        max_length=16,
        choices=NotificationSeverity.choices,
        default=NotificationSeverity.INFO,
    )

    title = models.CharField(max_length=255)
    body = models.TextField(blank=True)

    target_type = models.ForeignKey(
        ContentType, on_delete=models.CASCADE, null=True, blank=True, related_name="+"
    )
    target_id = models.CharField(max_length=64, blank=True)
    target = GenericForeignKey("target_type", "target_id")
    target_path = models.CharField(max_length=255, blank=True)

    payload = models.JSONField(default=dict, blank=True)

    group_key = models.CharField(max_length=200, db_index=True)
    count = models.PositiveIntegerField(default=1)
    last_occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    read_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = STABLE_ORDER
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "group_key"),
                condition=models.Q(read_at__isnull=True),
                name="uniq_unread_notification_group",
            )
        ]
        indexes = [
            models.Index(
                fields=("tenant", "recipient", "-created_at", "-id"),
                name="notification_feed_idx",
            ),
            models.Index(
                fields=("tenant", "recipient", "severity"),
                condition=models.Q(read_at__isnull=True),
                name="notification_badge_idx",
            ),
            models.Index(
                fields=("tenant", "event_type", "-created_at"),
                name="notification_event_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.event_type} [{self.severity}] {self.title}"

    @property
    def is_read(self) -> bool:
        return self.read_at is not None


class NotificationPreference(TenantBaseModel):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notification_preferences",
    )
    event_type = models.CharField(max_length=64)
    in_app = models.BooleanField(default=True)
    push = models.BooleanField(default=False)

    class Meta:
        ordering = ("event_type",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "recipient", "event_type"),
                name="uniq_notification_pref_per_event",
            )
        ]
        indexes = [models.Index(fields=("tenant", "recipient"))]

    def __str__(self) -> str:
        return f"{self.recipient} {self.event_type} (in_app={self.in_app}, push={self.push})"


__all__ = ["STABLE_ORDER", "Notification", "NotificationPreference", "NotificationQuerySet"]
