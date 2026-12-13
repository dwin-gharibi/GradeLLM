from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

import structlog
from django.conf import settings
from django.db import transaction
from django.db.models.functions import Coalesce
from django.utils import timezone

from gradellm.actions.base import IN_FLIGHT, ActionRefused, actor_label
from gradellm.core.enums import RunStatus, StepStatus
from gradellm.core.exceptions import BudgetExceeded, ConfigurationError
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.services import (
    create_run,
    dispatch_run,
    lock_run_submission,
    reviewed_input_error,
)
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class CancelOutcome:
    run: EvaluationRun
    stopped: bool
    revoked: bool
    detail: str


@transaction.atomic
def requeue(
    *, run: EvaluationRun, actor, bust_cache: bool = False, reason: str = ""
) -> EvaluationRun:
    try:
        run.submission = lock_run_submission(run.submission, lock_assignment=True)
    except ConfigurationError as exc:
        raise ActionRefused(str(exc), status_code=409) from exc
    blocking = (
        EvaluationRun.objects.filter(
            tenant=run.tenant, submission=run.submission, status__in=IN_FLIGHT
        )
        .order_by("-created_at")
        .first()
    )
    if blocking is not None:
        raise ActionRefused(
            f"run {blocking.id} is already {blocking.status} for this submission. "
            "Cancel it before starting another, or wait for it to finish.",
            status_code=409,
        )

    if problem := reviewed_input_error(run, repeat_tests=True):
        raise ActionRefused(problem, status_code=409)
    options = {key: value for key, value in (run.options or {}).items() if key != "cache_salt"}
    options["requeued_from"] = str(run.id)
    if reason.strip():
        options["requeue_reason"] = reason.strip()
    if bust_cache:
        options["cache_salt"] = uuid4().hex

    try:
        fresh = create_run(
            submission=run.submission,
            rubric=run.rubric,
            options=options,
            triggered_by=actor,
        )
    except ConfigurationError as exc:
        raise ActionRefused(str(exc), status_code=409) from exc
    except BudgetExceeded as exc:
        raise ActionRefused(str(exc), status_code=429) from exc

    pins = run.options.get("test_suite_fingerprints")
    if pins is not None and pins != fresh.options.get("test_suite_fingerprints"):
        raise ActionRefused(
            "The selected tests changed. Review them before grading again.", status_code=409
        )
    fresh.replay_of = run
    fresh.save(update_fields=["replay_of", "updated_at"])

    record_audit(
        tenant=run.tenant,
        action="run.requeued",
        actor=actor,
        target=run,
        payload={
            "new_run_id": str(fresh.id),
            "bust_cache": bust_cache,
            "reason": reason.strip(),
        },
    )
    task_id = dispatch_run(fresh, api_key=getattr(actor, "api_key", None))
    logger.info(
        "run.requeued",
        run_id=str(run.id),
        new_run_id=str(fresh.id),
        bust_cache=bust_cache,
        task_id=task_id,
        actor=actor_label(actor),
    )
    fresh.refresh_from_db()
    return fresh


def cancel(*, run: EvaluationRun, actor, reason: str = "") -> CancelOutcome:
    if run.status not in IN_FLIGHT:
        raise ActionRefused(
            f"run {run.id} is {run.status} and is not in flight, so there is nothing "
            "to cancel.",
            status_code=409,
        )

    now = timezone.now()
    stopped = EvaluationRun.objects.filter(
        pk=run.pk, status=RunStatus.PENDING, started_at__isnull=True
    ).update(
        status=RunStatus.CANCELLED,
        pending_queue=None,
        cancel_requested_at=now,
        finished_at=now,
        updated_at=now,
    )

    revoked = False
    if stopped:
        run.steps.filter(status__in=(StepStatus.PENDING, StepStatus.READY)).update(
            status=StepStatus.SKIPPED,
            error="the run was cancelled before it started",
            finished_at=now,
            updated_at=now,
        )
        if not run.awaiting_dispatch:
            revoked = _revoke(run)
        detail = "The run had not started; it is cancelled and will not execute."
    else:
        accepted = EvaluationRun.objects.filter(pk=run.pk, status__in=IN_FLIGHT).update(
            cancel_requested_at=Coalesce("cancel_requested_at", now), updated_at=now
        )
        if not accepted:
            run.refresh_from_db()
            raise ActionRefused(f"run {run.id} is {run.status}", status_code=409)
        detail = (
            "The run is already executing. The step in progress will finish - it cannot "
            "be interrupted from here - and the orchestrator will stop before the next "
            "one. No grade will be produced."
        )

    record_audit(
        tenant=run.tenant,
        action="run.cancelled",
        actor=actor,
        target=run,
        payload={
            "reason": reason.strip(),
            "stopped_before_start": bool(stopped),
            "task_revoked": revoked,
        },
    )
    logger.info(
        "run.cancel_requested",
        run_id=str(run.id),
        stopped=bool(stopped),
        revoked=revoked,
        actor=actor_label(actor),
    )
    run.refresh_from_db()
    return CancelOutcome(run=run, stopped=bool(stopped), revoked=revoked, detail=detail)


def _revoke(run: EvaluationRun) -> bool:
    if not run.celery_task_id:
        return False
    if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
        return False

    from celery import current_app

    try:
        current_app.control.revoke(run.celery_task_id)
    except Exception as exc:
        logger.warning(
            "run.revoke_failed", run_id=str(run.id), error=f"{type(exc).__name__}: {exc}"
        )
        return False
    return True
