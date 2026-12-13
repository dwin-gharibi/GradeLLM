from __future__ import annotations

import pytest

from gradellm.core.enums import EvidenceKind, Modality
from gradellm.evidence.models import Evidence
from gradellm.scoring.aggregator import partition_evidence
from gradellm.scoring.calibration import confidence_for_criterion

pytestmark = pytest.mark.django_db


def test_submission_scoped_steps_do_not_share_a_cache_key(tenant, assignment, rubric, learner):
    from gradellm.evaluation.orchestrator import asset_view
    from gradellm.submissions.models import Learner
    from gradellm.submissions.services import IncomingFile, ingest_submission
    from gradellm.workers.base import WorkerContext, worker_registry

    def context_for(files):
        other = Learner.objects.create(tenant=tenant, display_name="Someone else")
        submission = ingest_submission(
            tenant=tenant, assignment=assignment, learner=other, files=files
        )
        return WorkerContext(
            run_id="",
            tenant_slug=tenant.slug,
            assets=[asset_view(a) for a in submission.assets.all()],
            criteria=[],
        )

    worker = worker_registry.get("rules.evaluate")
    first = worker.cache_key(context_for([IncomingFile(path="a.py", data=b"x = 1\n")]))
    second = worker.cache_key(context_for([IncomingFile(path="a.py", data=b"x = 2\n")]))

    assert first != second, "different submissions must not share a step cache key"


def test_identical_content_still_shares_a_cache_key(tenant, assignment, rubric):
    from gradellm.evaluation.orchestrator import asset_view
    from gradellm.submissions.models import Learner
    from gradellm.submissions.services import IncomingFile, ingest_submission
    from gradellm.workers.base import WorkerContext, worker_registry

    def context_for(name, paths_and_data):
        learner = Learner.objects.create(tenant=tenant, display_name=name)
        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[IncomingFile(path=p, data=d) for p, d in paths_and_data],
        )
        return WorkerContext(
            run_id="",
            tenant_slug=tenant.slug,
            assets=[asset_view(a) for a in submission.assets.all()],
            criteria=[],
        )

    worker = worker_registry.get("rules.evaluate")
    files = [("a.py", b"x = 1\n"), ("b.py", b"y = 2\n")]
    first = worker.cache_key(context_for("A", files))
    second = worker.cache_key(context_for("B", list(reversed(files))))

    assert first == second, "identical content should still hit the cache"


def _evidence(tenant, run, **kwargs):
    return Evidence.objects.create(tenant=tenant, run=run, **kwargs)


def test_submission_wide_evidence_reaches_a_kind_scoped_criterion(tenant, rubric, submission):
    from gradellm.evaluation.services import create_run

    run = create_run(submission=submission, rubric=rubric)
    criteria = list(rubric.criteria.all())
    scoped = [c for c in criteria if c.applies_to_kinds]
    assert scoped, "this fixture needs a criterion with an asset-kind filter"

    row = _evidence(
        tenant,
        run,
        kind=EvidenceKind.METRIC,
        modality=Modality.EXECUTION,
        key="tests.pass_ratio",
        summary="2/4 tests passed",
        value={"value": 0.5},
        normalized_value=0.5,
        producer="sandbox.tests",
        asset=None,
    )

    grouped = partition_evidence(criteria, [row])

    for criterion in scoped:
        assert row in grouped[criterion.key], (
            f"{criterion.key} scoped to {criterion.applies_to_kinds} dropped "
            "submission-wide execution evidence"
        )


def test_asset_scoped_evidence_still_respects_the_kind_filter(tenant, rubric, submission):
    from gradellm.evaluation.services import create_run

    run = create_run(submission=submission, rubric=rubric)
    criteria = list(rubric.criteria.all())
    markdown_asset = submission.assets.filter(kind="markdown").first()
    assert markdown_asset is not None

    row = _evidence(
        tenant,
        run,
        kind=EvidenceKind.METRIC,
        modality=Modality.STATIC,
        key="doc.word_count",
        value={"value": 78},
        producer="doc.statistics",
        asset=markdown_asset,
    )

    grouped = partition_evidence(criteria, [row])

    for criterion in criteria:
        kinds = criterion.applies_to_kinds or []
        if kinds and "markdown" not in kinds:
            assert row not in grouped[criterion.key]


CORRECTNESS_MIX = {"execution": 0.55, "static": 0.20, "rule": 0.10, "judge": 0.15}


def test_a_missing_dominant_modality_costs_confidence():
    reported = [
        (Modality.STATIC, 0.20, 12),
        (Modality.RULE, 0.10, 6),
        (Modality.JUDGE, 0.15, 3),
    ]
    without_execution, reason = confidence_for_criterion(
        modality_results=reported,
        evidence_count=21,
        error_count=0,
        disagreement=0.05,
        deterministic_only=False,
        intended_weights=CORRECTNESS_MIX,
        judge_panel_size=3,
    )
    with_execution, _ = confidence_for_criterion(
        modality_results=[*reported, (Modality.EXECUTION, 0.55, 5)],
        evidence_count=26,
        error_count=0,
        disagreement=0.05,
        deterministic_only=False,
        intended_weights=CORRECTNESS_MIX,
        judge_panel_size=3,
    )

    assert without_execution < with_execution
    assert "execution" in reason and "55%" in reason


def test_removing_the_judges_cannot_raise_confidence():
    with_panel, _ = confidence_for_criterion(
        modality_results=[(Modality.STATIC, 0.20, 12), (Modality.JUDGE, 0.15, 3)],
        evidence_count=15,
        error_count=0,
        disagreement=0.0,
        deterministic_only=False,
        intended_weights=CORRECTNESS_MIX,
        judge_panel_size=3,
    )
    without_panel, _ = confidence_for_criterion(
        modality_results=[(Modality.STATIC, 0.20, 12)],
        evidence_count=12,
        error_count=0,
        disagreement=0.0,
        deterministic_only=True,
        intended_weights=CORRECTNESS_MIX,
        judge_panel_size=0,
    )

    assert without_panel < with_panel


def test_a_lone_judge_is_worth_less_than_a_panel_that_agreed():
    common = {
        "modality_results": [(Modality.STATIC, 0.20, 12), (Modality.JUDGE, 0.15, 3)],
        "evidence_count": 15,
        "error_count": 0,
        "disagreement": 0.0,
        "deterministic_only": False,
        "intended_weights": CORRECTNESS_MIX,
    }
    alone, _ = confidence_for_criterion(**common, judge_panel_size=1)
    panel, _ = confidence_for_criterion(**common, judge_panel_size=3)

    assert alone < panel


def test_the_deterministic_floor_needs_real_coverage():
    thin, _ = confidence_for_criterion(
        modality_results=[(Modality.RULE, 0.10, 4)],
        evidence_count=4,
        error_count=0,
        disagreement=0.0,
        deterministic_only=True,
        intended_weights=CORRECTNESS_MIX,
        judge_panel_size=0,
    )
    assert thin < 0.85, "the deterministic floor must not apply to 10% coverage"

    broad, _ = confidence_for_criterion(
        modality_results=[
            (Modality.EXECUTION, 0.55, 5),
            (Modality.STATIC, 0.20, 12),
            (Modality.RULE, 0.10, 6),
        ],
        evidence_count=23,
        error_count=0,
        disagreement=0.0,
        deterministic_only=True,
        intended_weights={"execution": 0.55, "static": 0.20, "rule": 0.10},
        judge_panel_size=0,
    )
    assert broad >= 0.85, "fully covered deterministic evidence should keep its floor"


def test_a_missing_required_judge_verdict_holds_a_grade_even_with_low_review_threshold(
    tenant, rubric, submission
):
    from gradellm.evaluation.services import create_run
    from gradellm.scoring.aggregator import aggregate_criterion

    rubric.review_confidence_threshold = 0
    run = create_run(submission=submission, rubric=rubric)
    row = _evidence(
        tenant,
        run,
        key="judge.no_verdict",
        kind=EvidenceKind.ERROR,
        modality=Modality.JUDGE,
        summary="The requested panel returned no verdict.",
        value={},
        producer="judge.panel",
    )
    result = aggregate_criterion(run=run, criterion=rubric.criteria.first(), evidence=[row])
    assert result.needs_review
    assert "no verdict" in result.review_reason


@pytest.mark.parametrize("applicable", [True, False], ids=["failed-review", "inapplicable"])
def test_optional_judge_failure_blocks_release_only_when_requested(
    tenant, rubric, submission, monkeypatch, applicable
):
    from gradellm.configuration.policy import apply_release
    from gradellm.configuration.services import save_configuration
    from gradellm.core.enums import RunStatus
    from gradellm.core.exceptions import JudgeError
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.judges.base import JudgeVerdict, judge_registry

    save_configuration(tenant, {"policy": {"auto_release": True}})
    rubric.review_confidence_threshold = 0.1
    rubric.save(update_fields=["review_confidence_threshold"])
    rubric.criteria.filter(key="documentation").update(
        is_optional=True, applies_to_kinds=["markdown" if applicable else "image"]
    )

    def judge(request):
        if request.criterion_key == "documentation":
            raise JudgeError("Reviewer unavailable")
        return JudgeVerdict(request.max_score, request.max_score, "Complete", model="test")

    monkeypatch.setattr(judge_registry.get("heuristic"), "judge", judge)
    run = create_run(
        submission=submission,
        rubric=rubric,
        options={"workers": ["judge.panel"], "judges": ["heuristic"]},
    )
    run = run_evaluation(run)
    score = run.criterion_scores.get(criterion__key="documentation")
    assert score.breakdown["modalities"] == []
    failures = run.evidence.filter(key="judge.no_verdict", criterion=score.criterion)
    assert failures.exists() is applicable
    assert run.grade.total_points == run.grade.max_points == 75
    assert run.grade.needs_human_review is applicable
    assert score.needs_review is applicable
    if applicable:
        assert run.status == RunStatus.NEEDS_REVIEW
        assert "no verdict" in score.review_reason
        assert run.grade.review_reasons == [f"documentation: {score.review_reason}"]
    else:
        assert run.status == RunStatus.COMPLETED
    assert apply_release(run).release is not applicable
    run.grade.refresh_from_db()
    assert run.grade.is_released is not applicable


def test_optional_panel_worker_failure_holds_grade_at_zero_review_threshold(
    tenant, rubric, submission
):
    from gradellm.evaluation.services import create_run
    from gradellm.scoring.aggregator import aggregate_run, aggregate_stored_scores

    rubric.criteria.filter(key="documentation").update(is_optional=True)
    run = create_run(submission=submission, rubric=rubric)
    run.rubric.review_confidence_threshold = 0
    optional = rubric.criteria.get(key="documentation")
    _evidence(
        tenant,
        run,
        criterion=optional,
        producer="judge.panel",
        key="worker.judge.panel.failed",
        kind=EvidenceKind.ERROR,
        modality=Modality.DERIVED,
        summary="The worker stopped.",
    )

    result = aggregate_run(run)
    assert result.needs_human_review
    assert result.review_reasons[0].startswith("documentation:")
    revised = aggregate_stored_scores(run, run.grade)
    assert revised.review_reasons == result.review_reasons

    _evidence(
        tenant,
        run,
        criterion=optional,
        producer="judge.panel",
        key="judge.documentation",
        kind=EvidenceKind.JUDGMENT,
        modality=Modality.JUDGE,
        normalized_value=1,
    )
    recovered = aggregate_run(run, reassess={optional.key})
    assert not recovered.needs_human_review


def test_old_empty_optional_score_does_not_block_a_revised_grade(tenant, rubric, submission):
    from gradellm.evaluation.services import create_run
    from gradellm.scoring.aggregator import aggregate_stored_scores
    from gradellm.scoring.models import Grade

    rubric.criteria.filter(key="documentation").update(is_optional=True)
    run = create_run(submission=submission, rubric=rubric)
    previous = Grade.objects.create(tenant=tenant, run=run)
    for criterion in rubric.criteria.all():
        run.criterion_scores.create(
            tenant=tenant,
            criterion=criterion,
            max_points=criterion.weight,
            confidence=0 if criterion.is_optional else 1,
            breakdown={"modalities": []} if criterion.is_optional else {},
            needs_review=criterion.is_optional,
            review_reason=(
                "no evidence was produced for this criterion" if criterion.is_optional else ""
            ),
        )
    revised = aggregate_stored_scores(run, previous)
    assert revised.max_points == 75
    assert not revised.needs_human_review
