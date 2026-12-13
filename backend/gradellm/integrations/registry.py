from __future__ import annotations

import time
from uuid import uuid4

import structlog

from gradellm.integrations import egress
from gradellm.integrations.base import connector_registry, scrub, submission_delivery_id
from gradellm.integrations.delivery import (
    GRADEBOOKS,
    REPOSITORIES,
    for_destination,
    within_scope,
)
from gradellm.integrations.models import Connection, SyncLog

logger = structlog.get_logger(__name__)


def notify_connectors(tenant, *, event: str, payload: dict) -> int:
    delivered, _ = dispatch_connectors(tenant, event=event, payload=payload)
    return delivered


def dispatch_connectors(
    tenant, *, event: str, payload: dict, connection_ids: list[str] | None = None
) -> tuple[int, list[str]]:
    from gradellm.configuration.resolution import resolve_config
    from gradellm.configuration.schemas import NOTIFIABLE_EVENTS
    from gradellm.evaluation.locking import run_lock

    routing = resolve_config(tenant).integrations
    if event in NOTIFIABLE_EVENTS and event not in routing.notify_events:
        return 0, []
    allowed = set(routing.allowed_connectors)
    active = Connection.objects.filter(tenant=tenant, is_active=True, tenant__is_active=True)
    if connection_ids is not None:
        active = active.filter(pk__in=connection_ids)
    connections = [
        connection
        for connection in active
        if event in (connection.subscribed_events or [])
        and (not allowed or connection.connector in allowed)
    ]

    if not connections:
        return 0, []

    from django.core.exceptions import ValidationError

    from gradellm.evaluation.models import EvaluationRun
    from gradellm.submissions.models import Submission

    assignment_id = payload.get("assignment_id")
    submission = None
    run = None
    if any(
        c.config.get("delivery_assignments") or c.connector in GRADEBOOKS | REPOSITORIES
        for c in connections
    ):
        try:
            if payload.get("run_id"):
                run = (
                    EvaluationRun.objects.select_related("submission", "grade")
                    .filter(tenant=tenant, pk=payload["run_id"], submission__tenant=tenant)
                    .first()
                )
                submission = run.submission if run else None
            elif payload.get("submission_id"):
                submission = Submission.objects.filter(
                    tenant=tenant, pk=payload["submission_id"]
                ).first()
        except (ValidationError, ValueError):
            submission = None
        if payload.get("run_id") or payload.get("submission_id"):
            assignment_id = submission.assignment_id if submission else None

    delivered = 0
    failed = []
    for connection in connections:
        if not within_scope(connection, assignment_id):
            continue
        connector = connector_registry.try_get(connection.connector)
        if connector is None or not connector.is_sink:
            continue

        receipt_id = submission_delivery_id(connection, event, payload)
        if receipt_id:
            with run_lock(receipt_id):
                if SyncLog.objects.filter(tenant=tenant, pk=receipt_id).exists():
                    continue
                succeeded = _deliver(
                    connection, connector, event, payload, submission, run, receipt_id
                )
        else:
            succeeded = _deliver(connection, connector, event, payload, submission, run)
        if succeeded:
            delivered += 1
        elif succeeded is False:
            failed.append(str(connection.pk))

    return delivered, failed


def _deliver(connection, connector, event, payload, submission, run, receipt_id=None):
    started = time.perf_counter()
    try:
        destination = for_destination(connection, event, payload, submission, run=run)
        if destination is None:
            return None
        if connection.connector in REPOSITORIES and event == "run.completed":
            if not run or not hasattr(run, "grade"):
                return None
            destination["passed"] = run.grade.passed
        egress.guard_config(connection.config, credentials=connection.credentials)
        result = connector.deliver(connection, event=event, payload=destination)
        succeeded = result.delivered
        detail = result.detail
    except Exception as exc:
        logger.warning(
            "integration.deliver_failed",
            error_type=type(exc).__name__,
            connector=connection.connector,
            delivery_event=event,
        )
        succeeded = False
        detail = f"{type(exc).__name__}: {exc}"

    detail = scrub(detail, connection)

    SyncLog.objects.create(
        id=receipt_id if succeeded and receipt_id else uuid4(),
        tenant_id=connection.tenant_id,
        connection=connection,
        direction="outbound",
        event=event,
        succeeded=succeeded,
        items=1 if succeeded else 0,
        detail=detail[:2000],
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
    if succeeded:
        if connection.last_error:
            Connection.objects.filter(
                pk=connection.pk, last_error=connection.last_error
            ).update(last_error="")
    else:
        Connection.objects.filter(pk=connection.pk).update(last_error=detail[:2000])
    return succeeded


def available_connectors() -> list[dict]:
    return [
        {
            **connector.describe(),
            "secret_config": list(connector.secret_config),
            "required_credentials": list(connector.required_credentials),
        }
        for connector in connector_registry.all()
    ]
