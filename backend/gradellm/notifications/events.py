from __future__ import annotations

from dataclasses import dataclass

from django.db import models


class NotificationSeverity(models.TextChoices):
    INFO = "info", "Info"
    WARNING = "warning", "Warning"
    ERROR = "error", "Error"
    CRITICAL = "critical", "Critical"


SEVERITY_ORDER: tuple[str, ...] = (
    NotificationSeverity.CRITICAL,
    NotificationSeverity.ERROR,
    NotificationSeverity.WARNING,
    NotificationSeverity.INFO,
)


@dataclass(frozen=True, slots=True)
class EventSpec:
    event_type: str
    severity: str
    description: str
    default_in_app: bool = True
    default_push: bool = False


RUN_COMPLETED = "run.completed"
RUN_NEEDS_REVIEW = "run.needs_review"
RUN_FAILED = "run.failed"
EXPORT_READY = "export.ready"
EXPORT_FAILED = "export.failed"
WEBHOOK_FAILING = "webhook.failing"
SPEND_THRESHOLD = "tenant.spend_threshold"
JUDGE_UNAVAILABLE = "judge.unavailable"


CATALOGUE: dict[str, EventSpec] = {
    spec.event_type: spec
    for spec in (
        EventSpec(
            RUN_COMPLETED,
            NotificationSeverity.INFO,
            "An evaluation finished and produced a grade.",
            default_push=False,
        ),
        EventSpec(
            RUN_NEEDS_REVIEW,
            NotificationSeverity.WARNING,
            "A grade was held for a human to look at.",
            default_push=False,
        ),
        EventSpec(
            RUN_FAILED,
            NotificationSeverity.ERROR,
            "An evaluation could not be completed.",
            default_push=True,
        ),
        EventSpec(
            EXPORT_READY,
            NotificationSeverity.INFO,
            "A bulk export finished and can be downloaded.",
            default_push=False,
        ),
        EventSpec(
            EXPORT_FAILED,
            NotificationSeverity.ERROR,
            "A bulk export could not be built.",
            default_push=True,
        ),
        EventSpec(
            WEBHOOK_FAILING,
            NotificationSeverity.ERROR,
            "Inbound deliveries on a webhook endpoint keep failing.",
            default_push=True,
        ),
        EventSpec(
            SPEND_THRESHOLD,
            NotificationSeverity.WARNING,
            "This tenant has crossed a share of its daily model budget.",
            default_push=True,
        ),
        EventSpec(
            JUDGE_UNAVAILABLE,
            NotificationSeverity.ERROR,
            "A judge could not be used, so panels are running degraded.",
            default_push=True,
        ),
    )
}

EVENT_TYPES: tuple[str, ...] = tuple(CATALOGUE)

UNKNOWN = EventSpec(
    "unknown",
    NotificationSeverity.INFO,
    "An event this deployment has no catalogue entry for.",
    default_push=False,
)


def spec_for(event_type: str) -> EventSpec:
    return CATALOGUE.get(event_type, UNKNOWN)


def describe() -> list[dict]:
    return [
        {
            "event_type": spec.event_type,
            "severity": spec.severity,
            "description": spec.description,
            "default_in_app": spec.default_in_app,
            "default_push": spec.default_push,
        }
        for spec in CATALOGUE.values()
    ]


__all__ = [
    "CATALOGUE",
    "EVENT_TYPES",
    "EXPORT_FAILED",
    "EXPORT_READY",
    "JUDGE_UNAVAILABLE",
    "RUN_COMPLETED",
    "RUN_FAILED",
    "RUN_NEEDS_REVIEW",
    "SEVERITY_ORDER",
    "SPEND_THRESHOLD",
    "WEBHOOK_FAILING",
    "EventSpec",
    "NotificationSeverity",
    "describe",
    "spec_for",
]
