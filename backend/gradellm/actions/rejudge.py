from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from uuid import uuid4

import structlog
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from gradellm.actions.base import GRADED, IN_FLIGHT, ActionRefused, record_human_evidence
from gradellm.core.enums import EvidenceKind, JudgeMode, Modality, RunStatus, StepStatus
from gradellm.evaluation.locking import run_lock
from gradellm.evaluation.models import EvaluationRun, EvaluationStep
from gradellm.evaluation.services import reviewed_input_error
from gradellm.evidence.models import Evidence
from gradellm.scoring.models import Grade
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)

JUDGE_WORKER = "judge.panel"


@dataclass(slots=True)
class RejudgeOutcome:
    run: EvaluationRun
    judges: list[str]
    criteria: list[str]
    skipped: list[str] = field(default_factory=list)
    superseded: int = 0
    points_before: float = 0.0
    points_after: float = 0.0
    unreleased: bool = False


def rejudge(
    *,
    run: EvaluationRun,
    actor,
    judges: list[str],
    criteria: list[str] | None = None,
    stance: str | None = None,
    reason: str = "",
) -> RejudgeOutcome:
    if run.status in IN_FLIGHT:
        raise ActionRefused(
            f"run {run.id} is still {run.status}. Wait for it to finish, or cancel it, "
            "before re-judging.",
            status_code=409,
        )
    with run_lock(run.pk):
        run.refresh_from_db()
        return _rejudge_locked(run, actor, judges, criteria, stance, reason)


def _rejudge_locked(run, actor, judges, criteria, stance, reason) -> RejudgeOutcome:
    if run.status not in GRADED:
        raise ActionRefused(
            f"run {run.id} is {run.status} and has no grade to revise. Requeue it "
            "instead - re-judging only replaces opinions on evidence that already "
            "exists.",
            status_code=409,
        )

    if run.rubric.is_pipeline:
        raise ActionRefused(
            "Requeue this pipeline to rerun all stages in order.", status_code=409
        )
    if problem := reviewed_input_error(run):
        raise ActionRefused(problem, status_code=409)
    panel = _resolve_panel(judges)
    from gradellm.configuration.resolution import resolve_config

    limit = resolve_config(run.tenant, run.submission.assignment).judges.max_panel_size
    if len(panel) > limit:
        raise ActionRefused(f"Select at most {limit} judges.", status_code=400)
    mode = _resolve_stance(stance)
    chosen, skipped = _resolve_criteria(run, criteria)
    if not chosen:
        raise ActionRefused(
            "None of the requested criteria apply to this submission's assets, so "
            "there is nothing for a judge to look at.",
            status_code=409,
        )

    steps = _run_panel(run, chosen, panel=panel, mode=mode)
    with transaction.atomic():
        grade = Grade.objects.select_for_update().filter(run=run).first()
        points_before = float(grade.total_points) if grade else 0.0
        unreleased = bool(grade and grade.released_at)
        superseded = _supersede_previous_judgments(run, chosen, steps)
        result = _reaggregate(run, {criterion.key for criterion in chosen})

        outcome = RejudgeOutcome(
            run=run,
            judges=panel,
            criteria=[c.key for c in chosen],
            skipped=skipped,
            superseded=superseded,
            points_before=points_before,
            points_after=result.total_score,
            unreleased=unreleased,
        )

        payload = {
            "judges": panel,
            "criteria": outcome.criteria,
            "skipped_criteria": skipped,
            "stance": mode or run.rubric.judge_mode,
            "reason": reason.strip(),
            "superseded_evidence": superseded,
            "points_before": points_before,
            "points_after": outcome.points_after,
            "unreleased": unreleased,
        }
        record_audit(
            tenant=run.tenant, action="run.rejudged", actor=actor, target=run, payload=payload
        )
        record_human_evidence(
            run=run,
            action="rejudge",
            actor=actor,
            reason=reason.strip(),
            summary=(
                f"Re-judged {', '.join(outcome.criteria)} with {', '.join(panel)}: "
                f"{points_before:.1f} -> {outcome.points_after:.1f} points."
            ),
            detail={
                "judges": panel,
                "criteria": outcome.criteria,
                "points_before": points_before,
                "points_after": outcome.points_after,
            },
        )
    logger.info("run.rejudged", run_id=str(run.id), **payload)
    run.refresh_from_db()
    outcome.run = run
    return outcome


def _resolve_panel(judges: list[str]) -> list[str]:
    from gradellm.judges.base import judge_available, judge_registry

    names: list[str] = []
    for raw in judges or []:
        name = str(raw).strip()
        if name and name not in names:
            names.append(name)
    if not names:
        raise ActionRefused("Name at least one judge to re-run.", status_code=400)

    problems: list[str] = []
    for name in names:
        judge = judge_registry.try_get(name)
        if judge is None:
            problems.append(f"'{name}' is not registered in this deployment")
        elif not judge_available(judge):
            problems.append(
                f"'{name}' is registered but cannot run here - it is missing "
                "credentials or a dependency"
            )
    if problems:
        raise ActionRefused("Cannot re-judge: " + "; ".join(problems) + ".", status_code=400)
    return names


def _resolve_stance(stance: str | None) -> str:
    mode = (stance or "").strip()
    if mode and mode not in JudgeMode.values:
        raise ActionRefused(
            f"'{mode}' is not a judging stance. Choose one of: "
            f"{', '.join(JudgeMode.values)}.",
            status_code=400,
        )
    return mode


def _resolve_criteria(run: EvaluationRun, criteria: list[str] | None) -> tuple[list, list[str]]:
    all_criteria = list(run.rubric.criteria.prefetch_related("checks"))
    by_key = {criterion.key: criterion for criterion in all_criteria}

    if criteria is None:
        wanted = all_criteria
    else:
        requested = [str(key).strip() for key in criteria if str(key).strip()]
        unknown = sorted({key for key in requested if key not in by_key})
        if unknown:
            raise ActionRefused(
                f"rubric {run.rubric.slug}@{run.rubric.version} has no criteria named: "
                f"{', '.join(unknown)}.",
                status_code=400,
            )
        chosen_keys = set(requested)
        wanted = [c for c in all_criteria if c.key in chosen_keys]

    present_kinds = set(run.submission.assets.values_list("kind", flat=True))
    chosen, skipped = [], []
    for criterion in wanted:
        applies = set(criterion.applies_to_kinds or [])
        if applies and not (applies & present_kinds):
            skipped.append(criterion.key)
        else:
            chosen.append(criterion)
    return chosen, skipped


def _run_panel(run: EvaluationRun, criteria: list, *, panel: list[str], mode: str) -> list:
    from gradellm.evaluation.orchestrator import Orchestrator
    from gradellm.workers.base import worker_registry

    worker = worker_registry.get(JUDGE_WORKER)
    overrides: dict = {
        "no_cache": True,
        "cache_salt": uuid4().hex,
    }
    if mode:
        overrides["judge_mode"] = mode
    orchestrator = Orchestrator(run, option_overrides=overrides)

    outputs = {
        step.worker: dict(step.output or {})
        for step in run.steps.filter(status__in=StepStatus.satisfied()).order_by("created_at")
    }

    steps = []
    for criterion in criteria:
        step = EvaluationStep.objects.create(
            tenant=run.tenant,
            run=run,
            worker=JUDGE_WORKER,
            worker_version=worker.version,
            label=f"{JUDGE_WORKER}:{criterion.key} (rejudge)",
            criterion=criterion,
            config={"judges": list(panel)},
            status=StepStatus.PENDING,
        )
        orchestrator.execute_step(step, outputs=dict(outputs))
        steps.append(step)
    return steps


def _supersede_previous_judgments(run: EvaluationRun, criteria: list, steps: list) -> int:
    superseded = 0
    now = timezone.now()

    for criterion, step in zip(criteria, steps, strict=True):
        replacement = (
            Evidence.objects.filter(run=run, step=step, kind=EvidenceKind.JUDGMENT)
            .order_by("created_at", "key", "id")
            .first()
        )
        if replacement is None:
            logger.warning("rejudge.no_verdict", run_id=str(run.id), criterion=criterion.key)
            continue

        superseded += (
            Evidence.objects.filter(
                run=run,
                criterion=criterion,
                producer=JUDGE_WORKER,
                superseded_by__isnull=True,
            )
            .filter(Q(modality=Modality.JUDGE) | Q(key__startswith="judge."))
            .exclude(step=step)
            .update(superseded_by=replacement, updated_at=now)
        )
    return superseded


def _reaggregate(run: EvaluationRun, reassess: set[str]):
    from gradellm.feedback.generator import generate_feedback
    from gradellm.scoring.aggregator import aggregate_run

    result = aggregate_run(run, reassess=reassess)
    report = generate_feedback(run, result)
    if report.released_at:
        report.released_at = None
        report.save(update_fields=["released_at", "updated_at"])

    totals = run.steps.aggregate(cost=Sum("cost_usd"), tokens=Sum("tokens_used"))
    run.total_cost_usd = totals["cost"] or Decimal("0")
    run.total_tokens = totals["tokens"] or 0
    run.status = RunStatus.NEEDS_REVIEW if result.needs_human_review else RunStatus.COMPLETED
    run.save(update_fields=["total_cost_usd", "total_tokens", "status", "updated_at"])
    return result
