from types import SimpleNamespace

import pytest

from gradellm.core.enums import EvidenceKind, Modality, RunStatus
from gradellm.core.exceptions import BudgetExceeded, JudgeError
from gradellm.evaluation.models import StepCacheEntry
from gradellm.evaluation.orchestrator import Orchestrator, criterion_view, run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.judges.base import judge_registry
from gradellm.workers.base import WorkerContext, worker_registry

pytestmark = pytest.mark.django_db

REVIEWERS = [
    ("agent.langgraph", "langgraph", "agent.unavailable", "agent.failed", "agent.refused"),
    (
        "judge.agentic",
        "agentic",
        "judge.agentic_unavailable",
        "judge.agentic_failed",
        "judge.refused",
    ),
]


@pytest.mark.parametrize(("worker", "flag", "unavailable", "failed", "refused"), REVIEWERS)
@pytest.mark.parametrize("failure", ["unknown", "provider", "refused", "skipped"])
def test_explicit_review_failure_holds_an_otherwise_scored_criterion(
    tenant, rubric, submission, mocker, worker, flag, unavailable, failed, refused, failure
):
    rubric.review_confidence_threshold = 0
    rubric.save(update_fields=["review_confidence_threshold"])
    criterion = rubric.criteria.get(key="quality")
    criterion.checks.create(
        tenant=tenant, key="review", check_type="judge", config={flag: True}
    )
    judge = judge_registry.get("langgraph-free")
    mocker.patch.object(judge, "is_available", return_value=True)
    call = mocker.patch.object(
        judge, "judge_with_sandbox", side_effect=JudgeError("Provider unavailable")
    )
    session = mocker.patch("gradellm.sandbox.providers.session_for_worker")
    session.return_value.provider = "fixture"
    if failure == "skipped":
        session.side_effect = BudgetExceeded("Budget exhausted")
    meter = mocker.patch("gradellm.spend.meter.SpendMeter.for_run_id").return_value
    meter.guard.return_value = SimpleNamespace(allowed=failure != "refused", reason="Policy")

    names = ["unknown-reviewer"] if failure == "unknown" else [judge.name]
    run = create_run(
        submission=submission,
        rubric=rubric,
        options={"workers": [worker], f"{flag}_judges": names},
    )
    Evidence.objects.create(
        tenant=tenant,
        run=run,
        criterion=criterion,
        key="judge.quality",
        kind=EvidenceKind.JUDGMENT,
        modality=Modality.JUDGE,
        normalized_value=1.0,
        judge="prior-panel-reviewer",
        producer="judge.panel",
    )
    run = run_evaluation(run)
    expected = {
        "unknown": unavailable,
        "provider": failed,
        "refused": refused,
        "skipped": "agent.skipped",
    }[failure]
    assert run.evidence.filter(
        producer=worker, key=expected, criterion=criterion, kind=EvidenceKind.ERROR
    ).exists()
    assert call.call_count == int(failure == "provider")
    score = run.criterion_scores.get(criterion=criterion)
    assert score.ratio == 1
    assert score.needs_review and "agent review" in score.review_reason
    assert run.status == RunStatus.NEEDS_REVIEW and run.grade.needs_human_review
    others = run.criterion_scores.exclude(criterion=criterion)
    assert not others.filter(needs_review=True).exists()
    step = run.steps.get(worker=worker, criterion=criterion)
    assert not StepCacheEntry.objects.filter(tenant=tenant, cache_key=step.cache_key).exists()


@pytest.mark.parametrize(
    ("name", "flag", "key"),
    [
        ("agent.langgraph", "langgraph", "agent.no_sandbox"),
        ("judge.agentic", "agentic", "judge.agentic_no_sandbox"),
    ],
)
def test_partial_availability_and_missing_required_sandbox_are_both_reported(
    name, flag, key, mocker, submission, rubric
):
    reviewer = judge_registry.get("langgraph-free")
    mocker.patch.object(reviewer, "is_available", return_value=True)
    mocker.patch("gradellm.sandbox.providers.session_for_worker", return_value=None)
    fallback = mocker.patch.object(reviewer, "judge")
    run = create_run(
        submission=submission,
        options={"workers": [name], flag: True, f"{flag}_judges": [reviewer.name, "missing"]},
    )
    worker = worker_registry.get(name)
    criterion = criterion_view(rubric.criteria.get(key="quality"))
    step = next(item for item in Orchestrator(run).plan().steps if item.worker_name == name)
    ctx = WorkerContext(
        run_id=str(run.pk),
        tenant_slug=run.tenant.slug,
        assets=[],
        criteria=[criterion],
        criterion=criterion,
        config={**step.config, "team": {"enabled": True}},
    )
    evidence = worker.builder(ctx)
    result = worker.run(ctx, evidence)
    errors = [draft for draft in evidence if draft.kind == EvidenceKind.ERROR]
    assert errors[0].value["unavailable"] == ["missing"]
    assert errors[1].key == key
    assert not result.cacheable
    fallback.assert_not_called()
