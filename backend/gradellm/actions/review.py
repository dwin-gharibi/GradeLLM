from __future__ import annotations

import structlog
from django.db import transaction
from django.utils import timezone

from gradellm.actions.base import (
    ActionRefused,
    actor_label,
    record_human_evidence,
    require_reason,
)
from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.feedback.models import FeedbackReport
from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)


@transaction.atomic
def release(*, run: EvaluationRun, actor, reason: str) -> Grade:
    reason = require_reason(reason, what="Releasing a grade")
    grade = _grade_for(run)
    if grade.released_at is not None:
        raise ActionRefused(
            f"This grade was already released at {grade.released_at.isoformat()}.",
            status_code=409,
        )

    now = timezone.now()
    grade.released_at = now
    grade.save(update_fields=["released_at", "updated_at"])
    from gradellm.configuration.policy import config_for, release_feedback

    release_feedback(run, config_for(run), now)
    run.grade = grade

    payload = {
        "run_id": str(run.id),
        "points": grade.total_points,
        "max_points": grade.max_points,
        "letter": grade.letter,
        "passed": grade.passed,
        "reason": reason,
        "released_by": actor_label(actor),
    }
    record_audit(
        tenant=run.tenant,
        action="grade.released",
        actor=actor,
        target=run,
        payload=payload,
    )
    record_human_evidence(
        run=run,
        action="released",
        actor=actor,
        reason=reason,
        summary=(
            f"{actor_label(actor)} released this grade "
            f"({grade.total_points:.1f}/{grade.max_points:.0f}): {reason}"
        ),
        detail={"points": grade.total_points, "released_at": now.isoformat()},
    )

    from gradellm.integrations.delivery import grade_event
    from gradellm.integrations.registry import notify_connectors

    released = grade_event(run, grade)
    transaction.on_commit(
        lambda: notify_connectors(run.tenant, event="grade.released", payload=released),
        robust=True,
    )
    logger.info("grade.released", run_id=str(run.id), actor=actor_label(actor))
    return grade


@transaction.atomic
def hold(*, run: EvaluationRun, actor, reason: str) -> Grade:
    reason = require_reason(reason, what="Holding a grade")
    grade = _grade_for(run)
    if grade.released_at is None:
        raise ActionRefused(
            "This grade has not been released, so there is nothing to hold.",
            status_code=409,
        )

    now = timezone.now()
    released_at = grade.released_at
    grade.released_at = None
    grade.needs_human_review = True
    grade.review_reasons = [
        *(grade.review_reasons or []),
        f"held by {actor_label(actor)}: {reason}",
    ]
    grade.save(
        update_fields=["released_at", "needs_human_review", "review_reasons", "updated_at"]
    )
    FeedbackReport.objects.filter(run=run).update(released_at=None, updated_at=now)

    if run.status == RunStatus.COMPLETED:
        run.status = RunStatus.NEEDS_REVIEW
        run.save(update_fields=["status", "updated_at"])

    record_audit(
        tenant=run.tenant,
        action="grade.held",
        actor=actor,
        target=run,
        payload={
            "run_id": str(run.id),
            "reason": reason,
            "was_released_at": released_at.isoformat(),
            "held_by": actor_label(actor),
        },
    )
    record_human_evidence(
        run=run,
        action="held",
        actor=actor,
        reason=reason,
        summary=f"{actor_label(actor)} held this grade for review: {reason}",
        detail={"was_released_at": released_at.isoformat()},
    )
    logger.info("grade.held", run_id=str(run.id), actor=actor_label(actor))
    return grade


@transaction.atomic
def override(
    *,
    run: EvaluationRun,
    actor,
    criterion_key: str,
    points: float,
    reason: str,
    use_for_calibration: bool = True,
) -> ScoreOverride:
    from gradellm.evaluation.services import apply_override
    from gradellm.rubrics.models import Criterion

    reason = require_reason(reason, what="Overriding a score")

    criterion = Criterion.objects.filter(rubric=run.rubric, key=criterion_key).first()
    if criterion is None:
        raise ActionRefused(
            f"rubric {run.rubric.slug}@{run.rubric.version} has no criterion "
            f"'{criterion_key}'.",
            status_code=400,
        )

    _grade_for(run)
    score = (
        CriterionScore.objects.select_for_update().filter(run=run, criterion=criterion).first()
    )
    if score is None:
        raise ActionRefused(
            f"run {run.id} has no score for '{criterion_key}' yet, so there is nothing "
            "to override.",
            status_code=409,
        )
    if score.excluded_from_grade:
        raise ActionRefused(
            "This optional criterion was excluded from the grade.",
            status_code=409,
        )

    try:
        new_points = float(points)
    except (TypeError, ValueError) as exc:
        raise ActionRefused("Points must be a number.", status_code=400) from exc
    if not 0.0 <= new_points <= score.max_points:
        raise ActionRefused(
            f"'{criterion_key}' is worth {score.max_points:g} points, so an override "
            f"of {new_points:g} is out of range.",
            status_code=400,
        )

    original_points = score.points
    record = apply_override(
        run=run,
        criterion=criterion,
        new_points=new_points,
        reviewer=actor,
        reason=reason,
        use_for_calibration=use_for_calibration,
    )

    grade = run.grade
    grade.adjustments = [
        *(grade.adjustments or []),
        {
            "type": "human_override",
            "criterion": criterion.key,
            "from": original_points,
            "to": new_points,
            "actor": actor_label(actor),
            "reason": reason,
            "override_id": str(record.id),
            "at": timezone.now().isoformat(),
        },
    ]
    grade.save(update_fields=["adjustments", "updated_at"])

    record_human_evidence(
        run=run,
        action="override",
        actor=actor,
        reason=reason,
        criterion=criterion,
        summary=(
            f"{actor_label(actor)} set '{criterion.key}' to {new_points:g} points "
            f"(the evaluator scored {original_points:g}): {reason}"
        ),
        detail={
            "criterion": criterion.key,
            "from": original_points,
            "to": new_points,
            "override_id": str(record.id),
        },
    )
    logger.info(
        "grade.overridden",
        run_id=str(run.id),
        criterion=criterion.key,
        actor=actor_label(actor),
    )
    return record


def _grade_for(run: EvaluationRun) -> Grade:
    grade = Grade.objects.select_for_update().filter(run=run).first()
    if grade is None:
        raise ActionRefused(f"run {run.id} has no grade - it is {run.status}.", status_code=409)
    return grade
