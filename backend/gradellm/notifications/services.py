from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import structlog
from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Max
from django.utils import timezone

from gradellm.notifications import events
from gradellm.notifications.models import Notification, NotificationPreference

logger = structlog.get_logger(__name__)

MAX_GROUP_LEN = 96


@dataclass(frozen=True, slots=True)
class Delivery:
    in_app: bool
    push: bool


def group_key(event_type: str, *, recipient=None, group: str = "") -> str:
    who = getattr(recipient, "pk", None) or "-"
    return f"{event_type}|{who}|{str(group)[:MAX_GROUP_LEN]}"


def delivery_for(tenant, recipient, event_type: str) -> Delivery:
    spec = events.spec_for(event_type)
    if getattr(recipient, "pk", None) is None:
        return Delivery(in_app=spec.default_in_app, push=spec.default_push)

    row = (
        NotificationPreference.objects.filter(
            tenant=tenant, recipient=recipient, event_type=event_type
        )
        .values("in_app", "push")
        .first()
    )
    if row is None:
        return Delivery(in_app=spec.default_in_app, push=spec.default_push)
    return Delivery(in_app=row["in_app"], push=row["push"])


def emit(
    *,
    tenant,
    event_type: str,
    title: str,
    body: str = "",
    severity: str | None = None,
    recipient=None,
    target=None,
    target_path: str = "",
    payload: dict | None = None,
    group: str = "",
    push_to_connectors: bool = True,
) -> Notification | None:
    spec = events.spec_for(event_type)
    try:
        delivery = delivery_for(tenant, recipient, event_type)
        if not delivery.in_app:
            return None

        key = group_key(event_type, recipient=recipient, group=group or event_type)
        notification, created = _fold_or_create(
            tenant=tenant,
            recipient=recipient,
            event_type=event_type,
            severity=severity or spec.severity,
            title=title,
            body=body,
            target=target,
            target_path=target_path,
            payload=payload or {},
            key=key,
        )
    except Exception:
        logger.exception(
            "notification.emit_failed",
            event_type=event_type,
            tenant=getattr(tenant, "slug", ""),
        )
        return None

    if created and delivery.push and push_to_connectors:
        _schedule_push(notification)
    return notification


def _fold_or_create(*, tenant, key: str, **fields) -> tuple[Notification, bool]:
    now = timezone.now()
    outstanding = Notification.objects.filter(
        tenant=tenant, group_key=key, read_at__isnull=True
    ).first()
    if outstanding is not None:
        return _fold(outstanding, now), False

    target = fields.pop("target", None)
    try:
        with transaction.atomic():
            created = Notification.objects.create(
                tenant=tenant,
                group_key=key,
                last_occurred_at=now,
                **_target_fields(target),
                **fields,
            )
        return created, True
    except IntegrityError:
        raced = Notification.objects.filter(
            tenant=tenant, group_key=key, read_at__isnull=True
        ).first()
        if raced is None:
            raise
        return _fold(raced, now), False


def _fold(notification: Notification, now) -> Notification:
    Notification.objects.filter(pk=notification.pk).update(
        count=F("count") + 1,
        last_occurred_at=now,
        updated_at=now,
    )
    notification.count += 1
    notification.last_occurred_at = now
    return notification


def _target_fields(target) -> dict:
    if target is None:
        return {}
    return {
        "target_type": ContentType.objects.get_for_model(target, for_concrete_model=False),
        "target_id": str(target.pk),
    }


def _schedule_push(notification: Notification) -> None:
    from gradellm.notifications.tasks import push_notification

    notification_id = str(notification.id)
    transaction.on_commit(lambda: push_notification.delay(notification_id), robust=True)


def unread_summary(tenant, user) -> dict:
    rows = (
        Notification.objects.filter(tenant=tenant)
        .visible_to(user)
        .unread()
        .values("severity")
        .annotate(total=Count("id"), latest=Max("created_at"))
    )

    by_severity = {severity: 0 for severity in events.SEVERITY_ORDER}
    total = 0
    latest = None
    for row in rows:
        by_severity[row["severity"]] = row["total"]
        total += row["total"]
        if latest is None or (row["latest"] and row["latest"] > latest):
            latest = row["latest"]

    highest = next((s for s in events.SEVERITY_ORDER if by_severity.get(s)), None)
    return {
        "unread": total,
        "by_severity": by_severity,
        "highest_severity": highest,
        "latest_at": latest,
    }


def mark_read(tenant, user, notification_id) -> Notification | None:
    notification = (
        Notification.objects.filter(tenant=tenant, id=notification_id).visible_to(user).first()
    )
    if notification is None:
        return None

    now = timezone.now()
    updated = Notification.objects.filter(pk=notification.pk, read_at__isnull=True).update(
        read_at=now, updated_at=now
    )
    if updated:
        notification.read_at = now
    return notification


def mark_all_read(tenant, user) -> int:
    now = timezone.now()
    return (
        Notification.objects.filter(tenant=tenant)
        .visible_to(user)
        .unread()
        .update(read_at=now, updated_at=now)
    )


def preferences_for(tenant, user) -> list[dict]:
    stored: dict[str, dict] = {}
    if getattr(user, "pk", None) is not None:
        stored = {
            row["event_type"]: row
            for row in NotificationPreference.objects.filter(
                tenant=tenant, recipient=user
            ).values("event_type", "in_app", "push")
        }

    resolved = []
    for spec in events.CATALOGUE.values():
        row = stored.get(spec.event_type)
        resolved.append(
            {
                "event_type": spec.event_type,
                "severity": spec.severity,
                "description": spec.description,
                "in_app": spec.default_in_app if row is None else row["in_app"],
                "push": spec.default_push if row is None else row["push"],
                "is_default": row is None,
            }
        )
    return resolved


@transaction.atomic
def set_preferences(tenant, user, wanted: list[dict]) -> list[dict]:
    for entry in wanted:
        event_type = entry["event_type"]
        spec = events.spec_for(event_type)
        in_app = bool(entry.get("in_app", spec.default_in_app))
        push = bool(entry.get("push", spec.default_push))

        if in_app == spec.default_in_app and push == spec.default_push:
            NotificationPreference.objects.filter(
                tenant=tenant, recipient=user, event_type=event_type
            ).delete()
            continue

        NotificationPreference.objects.update_or_create(
            tenant=tenant,
            recipient=user,
            event_type=event_type,
            defaults={"in_app": in_app, "push": push},
        )
    return preferences_for(tenant, user)


def prune(*, read_after_days: int, unread_after_days: int, now=None) -> dict:
    now = now or timezone.now()
    read_cutoff = now - timedelta(days=read_after_days)
    unread_cutoff = now - timedelta(days=unread_after_days)

    read_deleted, _ = Notification.objects.filter(
        read_at__isnull=False, read_at__lt=read_cutoff
    ).delete()
    unread_deleted, _ = Notification.objects.filter(
        read_at__isnull=True, created_at__lt=unread_cutoff
    ).delete()
    return {"read": read_deleted, "unread": unread_deleted}


__all__ = [
    "Delivery",
    "delivery_for",
    "emit",
    "group_key",
    "mark_all_read",
    "mark_read",
    "preferences_for",
    "prune",
    "set_preferences",
    "unread_summary",
]
