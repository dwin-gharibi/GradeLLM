from __future__ import annotations

import structlog
from django.conf import settings
from django.db import InterfaceError, OperationalError, transaction
from kombu.exceptions import OperationalError as BrokerError

from gradellm.core.enums import RunStatus
from gradellm.core.exceptions import BudgetExceeded, ConfigurationError
from gradellm.core.hashing import stable_hash
from gradellm.evaluation.models import EvaluationRun
from gradellm.rubrics.models import Rubric
from gradellm.tenancy import quotas
from gradellm.tenancy.models import Tenant

logger = structlog.get_logger(__name__)

_JUDGE_SELECTORS = {
    "judge.panel": "judges",
    "judge.agentic": "agentic_judges",
    "agent.langgraph": "langgraph_judges",
}


def brief_revision(assignment, rubric) -> str:
    return stable_hash(
        [
            assignment.pk,
            assignment.updated_at,
            assignment.instructions,
            assignment.description,
            assignment.due_at,
            assignment.late_penalty_per_day,
            rubric.pk,
            rubric.updated_at,
            rubric.fingerprint or rubric.compute_fingerprint(),
        ]
    )


def reviewed_input_error(run, *, repeat_tests: bool = False) -> str:
    revision = run.options.get("reviewed_brief")
    attempt = run.options.get("reviewed_attempt")
    if (attempt is not None and run.submission.attempt != attempt) or (
        revision is not None
        and brief_revision(run.submission.assignment, run.rubric) != revision
    ):
        return (
            "The submission, question or rubric changed. "
            "Review the current attempt in Grade work and start a new run."
        )
    if repeat_tests and "test_suite_fingerprints" in run.options:
        from gradellm.testing.selection import suites_for_run

        if suites_for_run(run.pk) is None:
            return "The selected tests changed. Review them in Grade work before grading again."
    return ""


def lock_run_submission(submission, *, lock_assignment: bool):
    from gradellm.submissions.models import Assignment, Submission

    rows = Submission.objects.select_for_update(no_key=True, of=("self",))
    if lock_assignment:
        try:
            assignment = Assignment.objects.select_for_update(no_key=True).get(
                pk=submission.assignment_id, tenant_id=submission.tenant_id
            )
        except Assignment.DoesNotExist as exc:
            raise ConfigurationError(
                "The selected assignment is no longer available. Choose another assignment."
            ) from exc
    else:
        rows = rows.select_related("assignment")
    try:
        current = rows.get(
            pk=submission.pk,
            tenant_id=submission.tenant_id,
            assignment_id=submission.assignment_id,
        )
    except Submission.DoesNotExist as exc:
        raise ConfigurationError(
            "The submission changed. Reopen it to review the current attempt."
        ) from exc
    if lock_assignment:
        current.assignment = assignment
    return current


@transaction.atomic
def create_run(
    *,
    submission,
    rubric=None,
    options: dict | None = None,
    triggered_by=None,
    enqueue: bool = False,
    api_key=None,
    grading_request_key: str | None = None,
    reviewed_brief: str | None = None,
    reviewed_attempt: int | None = None,
) -> EvaluationRun:
    submission = lock_run_submission(
        submission,
        lock_assignment=any(
            v is not None for v in (grading_request_key, reviewed_brief, reviewed_attempt)
        ),
    )
    if reviewed_attempt is not None and submission.attempt != reviewed_attempt:
        raise ConfigurationError(
            "A newer attempt arrived. Reopen the submission to review its files before grading."
        )
    if grading_request_key is not None:
        fingerprint = stable_hash([rubric.pk if rubric else None, options or {}])
        prior = (
            EvaluationRun.objects.filter(
                tenant_id=submission.tenant_id,
                submission=submission,
                options__grade_request_key=grading_request_key,
            )
            .order_by("created_at", "id")
            .first()
        )
        if prior is not None:
            if prior.options.get("grade_request_hash") != fingerprint:
                raise ConfigurationError("This request already started a different run.")
            return prior
        options = {
            **(options or {}),
            "grade_request_key": grading_request_key,
            "grade_request_hash": fingerprint,
        }
    rubric = rubric or submission.assignment.default_rubric
    if rubric is None:
        raise ConfigurationError(
            f"assignment '{submission.assignment.slug}' has no default rubric and "
            "none was supplied"
        )

    tenant = _admit_run(submission, rubric)

    try:
        rubric = Rubric.objects.select_for_update().get(tenant=tenant, pk=rubric.pk)
    except Rubric.DoesNotExist as exc:
        raise ConfigurationError("The selected rubric is no longer available.") from exc

    if (
        reviewed_brief is not None
        and brief_revision(submission.assignment, rubric) != reviewed_brief
    ):
        raise ConfigurationError(
            "The question or rubric changed. Review the current version before grading."
        )
    merged = _run_options(tenant, submission.assignment, rubric, options or {})
    if reviewed_brief is not None:
        merged["reviewed_brief"] = reviewed_brief
    if reviewed_attempt is not None:
        merged["reviewed_attempt"] = reviewed_attempt

    if not rubric.fingerprint:
        rubric.refresh_fingerprint()

    run = EvaluationRun.objects.create(
        tenant=tenant,
        submission=submission,
        rubric=rubric,
        options=merged,
        triggered_by=triggered_by if getattr(triggered_by, "pk", None) else None,
    )
    if enqueue:
        dispatch_run(run, api_key=api_key)
    logger.info(
        "run.created",
        run_id=str(run.id),
        submission=str(submission.id),
        rubric=f"{rubric.slug}@{rubric.version}",
    )
    return run


def _requested_judges(value, field: str, limit: int) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ConfigurationError(f"{field} must be a non-empty list of names.")
    if len(value) > limit:
        raise ConfigurationError(f"{field} may contain at most {limit} judges.")
    if any(not isinstance(name, str) or not name.strip() for name in value):
        raise ConfigurationError(f"{field} must contain non-empty judge names.")
    names = [name.strip() for name in value]
    if len(set(names)) != len(names):
        raise ConfigurationError(f"{field} must not contain duplicate judges.")
    return names


def _run_options(tenant, assignment, rubric, options):
    from gradellm.configuration.resolution import deep_merge, run_options_for
    from gradellm.testing.selection import pin_suite_selection

    defaults = run_options_for(tenant, assignment, rubric=rubric)
    for key in ("workers", "exclude_workers"):
        if key in options and (
            not isinstance(options[key], list)
            or not all(isinstance(item, str) for item in options[key])
        ):
            raise ConfigurationError(f"{key} must be a list of names.")
    overrides = options.get("worker_config", {})
    if not isinstance(overrides, dict) or not all(
        isinstance(row, dict) for row in overrides.values()
    ):
        raise ConfigurationError("worker_config must be a mapping of workers to settings.")
    merged = deep_merge(defaults, options)
    workers = merged["worker_config"]
    limit = defaults["max_panel_size"]
    merged["max_panel_size"] = limit
    for worker, field in _JUDGE_SELECTORS.items():
        names = _requested_judges(options[field], field, limit) if field in options else None
        override = overrides.get(worker, {})
        nested = field
        if worker == "judge.agentic" and "judges" in override:
            if field in override:
                raise ConfigurationError("Choose only one judge list for judge.agentic.")
            nested = "judges"
        if nested in override:
            names = _requested_judges(override[nested], f"{worker}.{nested}", limit)
        if names is not None:
            workers[worker] = {**workers.get(worker, {}), field: names}
            if nested != field:
                workers[worker].pop(nested)
            merged[field] = names
    merged["judges"] = workers["judge.panel"]["judges"]
    merged["sandbox"] = defaults["sandbox"]
    if "agent.langgraph" in workers:
        workers["agent.langgraph"]["team"] = (
            defaults["worker_config"].get("agent.langgraph", {}).get("team", {})
        )
    for field in ("budget_usd", "step_timeout_s"):
        value = merged.get(field)
        ceiling = defaults.get(field)
        if value is None:
            merged[field] = ceiling
        elif isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
            raise ConfigurationError(f"Invalid {field}.")
        elif ceiling is not None:
            merged[field] = min(value, ceiling)
    merged["no_cache"] = defaults["no_cache"] or bool(merged.get("no_cache"))
    merged["exclude_workers"] = sorted(
        set(defaults["exclude_workers"]) | set(merged["exclude_workers"])
    )
    if rubric.is_pipeline and "judge.stage" in merged["exclude_workers"]:
        raise ConfigurationError("Pipeline stages are disabled for this assignment.")
    for worker in ("judge.panel", "judge.stage"):
        workers[worker]["parallelism"] = defaults["worker_config"][worker]["parallelism"]
    workers["judge.stage"]["share_previous_scores"] = defaults["worker_config"]["judge.stage"][
        "share_previous_scores"
    ]
    pin_suite_selection(merged, assignment, rubric)
    return merged


def _admit_run(submission, rubric) -> Tenant:
    if (
        rubric.tenant_id != submission.tenant_id
        or submission.assignment.tenant_id != submission.tenant_id
    ):
        raise ConfigurationError(
            "The submission, assignment and rubric must share an organization."
        )
    tenant = Tenant.objects.select_for_update(no_key=True).get(pk=submission.tenant_id)
    active = (
        EvaluationRun.objects.filter(tenant=tenant)
        .exclude(status__in=RunStatus.terminal())
        .count()
    )
    if active >= tenant.max_concurrent_runs:
        raise ConfigurationError(
            f"tenant '{tenant.slug}' already has {active} runs in flight "
            f"(limit {tenant.max_concurrent_runs})"
        )
    budget = quotas.check_budget(tenant)
    _report_spend(tenant, budget)
    if not budget.allowed:
        raise BudgetExceeded(budget.reason)
    return tenant


def _report_spend(tenant, decision) -> None:
    share = decision.budget_share
    if share is None:
        return

    from gradellm.notifications import emitters

    thresholds = sorted(settings.GRADELLM.get("SPEND_ALERT_THRESHOLDS") or [], reverse=True)
    crossed = next((t for t in thresholds if share >= t), None)
    if crossed is None:
        return

    emitters.spend_threshold_crossed(
        tenant,
        spent_usd=decision.spent_usd,
        budget_usd=decision.budget_usd,
        share=crossed,
    )


@transaction.atomic
def dispatch_run(run: EvaluationRun, *, api_key=None) -> str:
    from gradellm.evaluation.placement import queue_for_run
    from gradellm.spend.services import attribute_run

    current = EvaluationRun.objects.select_for_update().get(pk=run.pk)
    if current.celery_task_id or current.is_terminal:
        run.celery_task_id = current.celery_task_id
        run.pending_queue = current.pending_queue
        return current.celery_task_id

    attribute_run(run, api_key)
    run.celery_task_id = str(run.pk)
    run.pending_queue = queue_for_run(run)
    run.save(update_fields=["celery_task_id", "pending_queue", "updated_at"])

    def publish():
        try:
            publish_pending_run(run.pk)
        except (BrokerError, InterfaceError, OperationalError) as exc:
            logger.warning(
                "run.dispatch_deferred", run=str(run.pk), error_type=type(exc).__name__
            )
        else:
            run.pending_queue = None

    if settings.CELERY_TASK_ALWAYS_EAGER:
        publish()
    else:
        transaction.on_commit(publish)
    return run.celery_task_id


@transaction.atomic
def publish_pending_run(run_id) -> bool:
    from gradellm.evaluation.tasks import execute_run

    run = EvaluationRun.objects.select_for_update().filter(pk=run_id).first()
    if run is None or run.pending_queue is None:
        return False
    if not run.is_terminal:
        execute_run.apply_async(
            args=[str(run.pk)],
            queue=run.pending_queue,
            task_id=run.celery_task_id,
            retry=True,
            retry_policy={"max_retries": 0},
        )
        logger.info("run.dispatched", run=str(run.pk), queue=run.pending_queue)
    run.pending_queue = None
    run.save(update_fields=["pending_queue"])
    return not run.is_terminal


@transaction.atomic
def replay_run(
    original: EvaluationRun, *, triggered_by=None, enqueue: bool = False, api_key=None
) -> EvaluationRun:
    if original.tenant_id != original.submission.tenant_id:
        raise ConfigurationError("The run and submission must share an organization.")
    original.submission = lock_run_submission(original.submission, lock_assignment=True)
    if problem := reviewed_input_error(original, repeat_tests=True):
        raise ConfigurationError(problem)
    tenant = _admit_run(original.submission, original.rubric)
    run = EvaluationRun.objects.create(
        tenant=tenant,
        submission=original.submission,
        rubric=original.rubric,
        options={**original.options, "replay_of": str(original.id)},
        replay_of=original,
        triggered_by=triggered_by if getattr(triggered_by, "pk", None) else None,
    )
    if enqueue:
        dispatch_run(run, api_key=api_key)
    logger.info("run.replay_created", original=str(original.id), replay=str(run.id))
    return run


@transaction.atomic
def apply_override(
    *,
    run: EvaluationRun,
    criterion,
    new_points: float,
    reviewer=None,
    reason: str = "",
    use_for_calibration: bool = True,
):
    from gradellm.feedback.generator import generate_feedback
    from gradellm.scoring.aggregator import aggregate_stored_scores
    from gradellm.scoring.calibration import record_override_for_calibration
    from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride

    grade = Grade.objects.select_for_update().get(run=run)
    score = CriterionScore.objects.select_for_update().get(run=run, criterion=criterion)
    if not 0.0 <= new_points <= score.max_points:
        raise ConfigurationError("Points must be within the criterion range.")
    if score.excluded_from_grade:
        raise ConfigurationError("This optional criterion was excluded from the grade.")
    override = ScoreOverride.objects.create(
        tenant=run.tenant,
        run=run,
        criterion=criterion,
        reviewer=reviewer if getattr(reviewer, "pk", None) else None,
        original_points=score.points,
        new_points=new_points,
        reason=reason,
        use_for_calibration=use_for_calibration,
    )

    score.points = new_points
    score.ratio = new_points / score.max_points if score.max_points else 0.0
    score.confidence = 1.0
    score.interval = 0.0
    score.needs_review = False
    score.review_reason = ""
    score.save(
        update_fields=[
            "points",
            "ratio",
            "confidence",
            "interval",
            "needs_review",
            "review_reason",
            "updated_at",
        ]
    )

    result = aggregate_stored_scores(run, grade)
    report = generate_feedback(run, result)
    run.report = report
    if report.released_at:
        report.released_at = None
        report.save(update_fields=["released_at", "updated_at"])
    run.status = RunStatus.NEEDS_REVIEW if result.needs_human_review else RunStatus.COMPLETED
    run.save(update_fields=["status", "updated_at"])

    record_override_for_calibration(override)

    from gradellm.tenancy.services import record_audit

    record_audit(
        tenant=run.tenant,
        action="grade.override",
        actor=reviewer,
        target=run,
        payload={
            "criterion": criterion.key,
            "from": override.original_points,
            "unreleased": bool(grade.released_at),
            "to": new_points,
            "reason": reason,
        },
    )
    return override
