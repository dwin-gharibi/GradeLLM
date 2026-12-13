from __future__ import annotations

import structlog
from celery import shared_task
from django.conf import settings

from gradellm.notifications.models import Notification

logger = structlog.get_logger(__name__)

DEFAULT_READ_RETENTION_DAYS = 30
DEFAULT_UNREAD_RETENTION_DAYS = 180


@shared_task(name="gradellm.notifications.tasks.push_notification")
def push_notification(notification_id: str) -> dict:
    from gradellm.integrations.registry import notify_connectors

    notification = (
        Notification.objects.select_related("tenant").filter(id=notification_id).first()
    )
    if notification is None:
        return {"notification": notification_id, "delivered": 0, "reason": "no such row"}

    delivered = notify_connectors(
        notification.tenant,
        event=notification.event_type,
        payload={
            "notification_id": str(notification.id),
            "event": notification.event_type,
            "severity": notification.severity,
            "title": notification.title,
            "body": notification.body,
            "path": notification.target_path,
            **(notification.payload or {}),
        },
    )
    return {"notification": notification_id, "delivered": delivered}


@shared_task(name="gradellm.notifications.tasks.prune_notifications")
def prune_notifications(
    read_after_days: int | None = None, unread_after_days: int | None = None
) -> dict:
    from gradellm.notifications import services

    config = settings.GRADELLM
    removed = services.prune(
        read_after_days=int(
            read_after_days
            if read_after_days is not None
            else config.get("NOTIFICATION_READ_RETENTION_DAYS", DEFAULT_READ_RETENTION_DAYS)
        ),
        unread_after_days=int(
            unread_after_days
            if unread_after_days is not None
            else config.get("NOTIFICATION_UNREAD_RETENTION_DAYS", DEFAULT_UNREAD_RETENTION_DAYS)
        ),
    )
    if removed["read"] or removed["unread"]:
        logger.info("notifications.pruned", **removed)
    return removed


__all__ = ["prune_notifications", "push_notification"]
