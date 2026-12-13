from __future__ import annotations

import structlog
from celery import shared_task
from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone
from kombu.exceptions import OperationalError as BrokerError

from gradellm.core.enums import RunStatus
from gradellm.core.exceptions import ConfigurationError, TransientError
from gradellm.evaluation.models import EvaluationRun

logger = structlog.get_logger(__name__)


@shared_task(
    bind=True,
    name="gradellm.evaluation.tasks.execute_run",
    autoretry_for=(TransientError, BrokerError, InterfaceError, OperationalError),
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)
def execute_run(self, run_id: str) -> dict:
    from gradellm.evaluation.orchestrator import run_evaluation

    run = EvaluationRun.objects.select_related(
        "tenant", "rubric", "submission__assignment"
    ).get(id=run_id)

    was_terminal = run.is_terminal
    if not was_terminal:
        run_evaluation(run, queue_followup=True)
    if run.pending_followup:
        _dispatch_followup(run_id)
    if was_terminal:
        logger.info("run.already_terminal", run_id=run_id, status=run.status)
        return {"run": run_id, "status": run.status, "skipped": True}

    return {
        "run": run_id,
        "status": run.status,
        "cost_usd": str(run.total_cost_usd),
        "tokens": run.total_tokens,
    }


@transaction.atomic
def _dispatch_followup(run_id: str) -> bool:
    run = EvaluationRun.objects.select_for_update().get(pk=run_id)
    if run.pending_followup is None:
        return False
    task = {
        RunStatus.COMPLETED: maybe_release_grade,
        RunStatus.NEEDS_REVIEW: notify_review_needed,
    }[run.pending_followup]
    task.delay(run_id)
    run.pending_followup = None
    run.save(update_fields=["pending_followup"])
    return True


@shared_task(name="gradellm.evaluation.tasks.dispatch_pending_followups")
def dispatch_pending_followups() -> int:
    pending = EvaluationRun.objects.exclude(pending_followup=None).order_by("created_at")
    run_ids = list(pending.values_list("pk", flat=True)[:100])
    return sum(_dispatch_followup(str(run_id)) for run_id in run_ids)


@shared_task(name="gradellm.evaluation.tasks.dispatch_pending_runs")
def dispatch_pending_runs() -> int:
    from gradellm.evaluation.services import publish_pending_run

    pending = EvaluationRun.objects.filter(pending_queue__isnull=False).order_by("created_at")
    return sum(
        publish_pending_run(pk) for pk in list(pending.values_list("pk", flat=True)[:100])
    )


@shared_task(name="gradellm.evaluation.tasks.maybe_release_grade")
def maybe_release_grade(run_id: str) -> dict:
    from django.conf import settings

    from gradellm.configuration.policy import apply_release, config_for

    run = (
        EvaluationRun.objects.select_related("tenant", "rubric", "submission__assignment")
        .filter(pk=run_id)
        .first()
    )
    if run is None or not hasattr(run, "grade"):
        return {"run": run_id, "released": False, "reason": "no grade"}
    if not config_for(run).policy.auto_release:
        return {"run": run_id, "released": False, "reason": "auto-release disabled"}

    decision = apply_release(run)
    if decision.release:
        return {"run": run_id, "released": True}
    if (
        decision.release_at
        and decision.release_at > timezone.now()
        and not settings.CELERY_TASK_ALWAYS_EAGER
    ):
        maybe_release_grade.apply_async(args=[run_id], eta=decision.release_at)
    return {"run": run_id, "released": False, "reason": "; ".join(decision.hold_reasons)}


@shared_task(name="gradellm.evaluation.tasks.notify_review_needed")
def notify_review_needed(run_id: str) -> dict:
    from gradellm.evaluation.locking import run_lock
    from gradellm.integrations.registry import notify_connectors
    from gradellm.tenancy.models import AuditLog
    from gradellm.tenancy.services import record_audit

    run = EvaluationRun.objects.get(pk=run_id)
    with run_lock(run.pk):
        run.refresh_from_db()
        event = "run.needs_review"
        if (
            run.status != RunStatus.NEEDS_REVIEW
            or AuditLog.objects.filter(
                tenant_id=run.tenant_id,
                action=event,
                target_type="EvaluationRun",
                target_id=run_id,
            ).exists()
        ):
            return {"run": run_id, "notified": 0}
        grade = run.grade
        payload = {
            "run_id": str(run.id),
            "submission_id": str(run.submission_id),
            "assignment_id": str(run.submission.assignment_id),
            "assignment": run.submission.assignment.slug,
            "reasons": grade.review_reasons,
            "confidence": grade.confidence,
            "points": grade.total_points,
            "max_points": grade.max_points,
        }
        delivered = notify_connectors(run.tenant, event=event, payload=payload)
        record_audit(tenant=run.tenant, action=event, target=run, payload=payload)
    return {"run": run_id, "notified": delivered}


@shared_task(name="gradellm.evaluation.tasks.evaluate_submission")
def evaluate_submission(submission_id: str, rubric_id: str | None = None) -> dict:
    from gradellm.evaluation.services import create_run
    from gradellm.rubrics.models import Rubric
    from gradellm.submissions.models import Submission

    submission = Submission.objects.select_related("assignment__default_rubric", "tenant").get(
        id=submission_id
    )
    rubric = None
    if rubric_id:
        rubric = Rubric.objects.filter(id=rubric_id, tenant_id=submission.tenant_id).first()
        if rubric is None:
            raise ConfigurationError(
                "The requested rubric is unavailable in this organization."
            )

    run = create_run(submission=submission, rubric=rubric, enqueue=True)
    return {"run": str(run.id), "submission": submission_id}


@shared_task(name="gradellm.evaluation.tasks.prune_step_cache")
def prune_step_cache(max_entries_per_tenant: int = 50_000) -> dict:
    from gradellm.evaluation.models import StepCacheEntry
    from gradellm.tenancy.models import Tenant

    removed = 0
    for tenant in Tenant.objects.filter(is_active=True):
        entries = StepCacheEntry.objects.filter(tenant=tenant).order_by("-hits", "-created_at")
        keep = list(entries.values_list("id", flat=True)[:max_entries_per_tenant])
        deleted, _ = StepCacheEntry.objects.filter(tenant=tenant).exclude(id__in=keep).delete()
        removed += deleted
    return {"removed": removed}


@shared_task(
    name="gradellm.evaluation.tasks.desktop_session",
    ignore_result=True,
    soft_time_limit=315,
    time_limit=335,
)
def desktop_session(run_id: str, key: str, slot: str, command: dict):
    from gradellm.sandbox.sessions import run_desktop

    run_desktop(run_id, key, slot, command)
