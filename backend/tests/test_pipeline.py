from __future__ import annotations

import pytest

from gradellm.core.enums import AssetKind, EvidenceKind, Modality, RunStatus, StepStatus
from gradellm.evaluation.orchestrator import Orchestrator, run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.feedback.models import FeedbackItem, FeedbackReport
from gradellm.scoring.models import CriterionScore, Grade

pytestmark = pytest.mark.django_db


def test_ingest_detects_kinds_and_languages(submission):
    by_path = {asset.path: asset for asset in submission.assets.all()}

    assert by_path["src/inventory.py"].kind == AssetKind.SOURCE_CODE
    assert by_path["src/inventory.py"].language == "python"
    assert by_path["README.md"].kind == AssetKind.MARKDOWN
    assert all(asset.content_hash for asset in by_path.values())


def test_plan_is_built_before_anything_executes(submission, rubric):
    run = create_run(submission=submission, rubric=rubric)
    plan = Orchestrator(run).plan()

    assert plan.steps, "the plan should contain steps"
    workers = {step.worker_name for step in plan.steps}
    assert "code.metrics" in workers
    assert "code.python_ast" in workers
    assert "structure.inspect" in workers
    judge_steps = [s for s in plan.steps if s.worker_name == "judge.panel"]
    assert len(judge_steps) == rubric.criteria.count()
    assert len(plan.order()) == len(plan.steps)


def test_run_judge_options_reach_steps_and_allow_worker_overrides(submission, rubric):
    run = create_run(
        submission=submission,
        rubric=rubric,
        options={
            "judges": ["or-nemotron-free"],
            "langgraph_judges": ["langgraph-free"],
            "worker_config": {"judge.panel": {"judges": ["heuristic"]}},
        },
    )
    steps = Orchestrator(run).plan().steps

    assert next(step for step in steps if step.worker_name == "judge.panel").config[
        "judges"
    ] == ["heuristic"]
    agent_step = next(step for step in steps if step.worker_name == "agent.langgraph")
    assert agent_step.config["langgraph_judges"] == ["langgraph-free"]


def test_full_run_produces_grade_evidence_and_feedback(submission, rubric):
    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    assert run.status in (RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)
    assert run.finished_at is not None
    assert run.manifest["rubric"]["fingerprint"] == rubric.fingerprint

    steps = list(run.steps.all())
    assert steps
    assert not [s for s in steps if s.status == StepStatus.FAILED], (
        "no step should fail on a well-formed submission: "
        + str([(s.label, s.error) for s in steps if s.status == StepStatus.FAILED])
    )

    evidence = list(Evidence.objects.filter(run=run))
    assert len(evidence) > 15
    keys = {item.key for item in evidence}
    assert "code.lines_total" in keys
    assert "syntax.valid" in keys
    assert "docs.docstring_coverage" in keys
    assert "structure.readme" in keys

    grade = Grade.objects.get(run=run)
    assert 0 <= grade.total_points <= grade.max_points
    assert grade.max_points == pytest.approx(100.0)
    assert 0.0 <= grade.confidence <= 1.0
    assert grade.interval_low <= grade.total_points <= grade.interval_high
    assert grade.letter

    scores = list(CriterionScore.objects.filter(run=run))
    assert len(scores) == rubric.criteria.count()
    for score in scores:
        assert 0.0 <= score.ratio <= 1.0
        assert score.breakdown["modalities"], f"{score.criterion.key} has no breakdown"

    report = FeedbackReport.objects.get(run=run)
    assert report.summary
    assert report.body["grade"]["max_points"] == pytest.approx(100.0)
    assert FeedbackItem.objects.filter(run=run).exists()


def test_every_feedback_item_is_evidence_backed(submission, rubric):
    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    uncited = [
        item
        for item in FeedbackItem.objects.filter(run=run).exclude(
            sentiment=FeedbackItem.Sentiment.NOTE
        )
        if not item.citations
    ]
    assert not uncited, f"{len(uncited)} feedback item(s) carry no citation"


def test_syntax_error_produces_critical_deterministic_evidence(
    tenant, assignment, rubric, learner
):
    from gradellm.submissions.services import IncomingFile, ingest_submission

    broken = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path="broken.py", data=b"def oops(:\n    pass\n")],
    )
    run = run_evaluation(create_run(submission=broken, rubric=rubric))

    violation = Evidence.objects.filter(
        run=run, key="syntax.valid", kind=EvidenceKind.VIOLATION
    ).first()
    assert violation is not None
    assert violation.severity == "critical"
    assert violation.modality == Modality.STATIC
    assert violation.locator.get("line")

    grade = Grade.objects.get(run=run)
    assert not grade.passed


def test_hardcoded_secret_is_flagged(tenant, assignment, rubric, learner):
    from gradellm.submissions.services import IncomingFile, ingest_submission

    risky = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[
            IncomingFile(
                path="config.py",
                data=b'API_KEY = "sk-live-abcdef1234567890"\n\n\ndef go():\n    return API_KEY\n',
            )
        ],
    )
    run = run_evaluation(create_run(submission=risky, rubric=rubric))

    finding = Evidence.objects.filter(run=run, key="security.hardcoded_secret").first()
    assert finding is not None
    assert finding.severity == "critical"


def test_worker_failure_does_not_fail_the_run(submission, rubric, monkeypatch):
    from gradellm.workers.base import worker_registry

    worker = worker_registry.get("code.metrics")

    def explode(ctx, evidence):
        raise RuntimeError("simulated worker crash")

    monkeypatch.setattr(worker, "run", explode)
    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    assert run.status in (RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)
    errors = Evidence.objects.filter(run=run, kind=EvidenceKind.ERROR)
    assert errors.exists()
    assert all(item.weight == 0.0 for item in errors)
    assert Grade.objects.filter(run=run).exists()


def test_step_cache_replays_identical_work(submission, rubric):
    first = run_evaluation(create_run(submission=submission, rubric=rubric))
    second = run_evaluation(create_run(submission=submission, rubric=rubric))

    cached = second.steps.filter(status=StepStatus.CACHED).count()
    assert cached > 0, "a re-run of identical inputs should hit the step cache"

    first_keys = sorted(Evidence.objects.filter(run=first).values_list("key", flat=True))
    second_keys = sorted(Evidence.objects.filter(run=second).values_list("key", flat=True))
    assert first_keys == second_keys

    replayed = Evidence.objects.filter(run=second, step__cache_hit=True)
    assert replayed.exists()
    assert set(replayed.values_list("cache_hit", "tokens_used", "cost_usd", "duration_ms")) == {
        (True, 0, 0, 0)
    }

    from gradellm.api.serializers import EvidenceSerializer
    from gradellm.exports.snapshot import evidence_snapshot

    row = replayed.first()
    replayed.filter(pk=row.pk).update(
        cache_hit=False, tokens_used=27, cost_usd=1, duration_ms=100
    )
    row.refresh_from_db()
    exported = next(
        item for item in evidence_snapshot(second)["rows"] if item["id"] == str(row.pk)
    )
    for representation in (EvidenceSerializer(row).data, exported):
        assert representation["cache_hit"] is True
        assert representation["tokens_used"] == representation["duration_ms"] == 0
        assert float(representation["cost_usd"]) == 0


def test_a_degraded_judge_result_is_retried_on_the_next_run(submission, rubric, monkeypatch):
    from gradellm.core.exceptions import ProviderRateLimited
    from gradellm.judges.base import judge_registry

    judge = judge_registry.get("or-nemotron-free")
    monkeypatch.setattr(judge, "is_available", lambda: True)

    def rate_limited(request):
        raise ProviderRateLimited(judge.name)

    monkeypatch.setattr(judge, "judge", rate_limited)
    options = {"judges": [judge.name, "heuristic"]}
    first = run_evaluation(create_run(submission=submission, rubric=rubric, options=options))
    second = run_evaluation(create_run(submission=submission, rubric=rubric, options=options))

    for run in (first, second):
        assert run.status == RunStatus.NEEDS_REVIEW
        assert run.grade.needs_human_review
        assert Evidence.objects.filter(run=run, key="judge.incomplete").exists()
        panel_steps = run.steps.filter(worker="judge.panel")
        assert panel_steps.exists()
        assert set(panel_steps.values_list("status", flat=True)) == {StepStatus.SUCCEEDED}
        assert Evidence.objects.filter(
            run=run, key="judge.failed", summary__contains="rate limited"
        ).exists()
        assert Evidence.objects.filter(
            run=run, kind=EvidenceKind.JUDGMENT, judge="heuristic-v1"
        ).exists()


def test_instructor_override_recalibrates_the_judge(submission, rubric):
    from gradellm.evaluation.services import apply_override
    from gradellm.scoring.models import JudgeReliability

    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    criterion = rubric.criteria.get(key="quality")
    score = CriterionScore.objects.get(run=run, criterion=criterion)

    apply_override(
        run=run,
        criterion=criterion,
        new_points=score.max_points,
        reason="Manually verified as excellent.",
    )

    score.refresh_from_db()
    assert score.points == score.max_points
    assert score.confidence == 1.0
    assert not score.needs_review

    assert JudgeReliability.objects.filter(tenant=run.tenant, criterion_key="quality").exists()


def test_duplicate_submission_is_detected(tenant, assignment, rubric, learner):
    from gradellm.submissions.models import Learner
    from gradellm.submissions.services import IncomingFile, ingest_submission

    source = b"def solve(n):\n    return n * 2\n"
    ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path="solution.py", data=source)],
    )
    other = Learner.objects.create(tenant=tenant, display_name="Copycat")
    copy = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=other,
        files=[IncomingFile(path="solution.py", data=source)],
    )

    run = run_evaluation(create_run(submission=copy, rubric=rubric))
    finding = Evidence.objects.filter(run=run, key="integrity.exact_duplicate").first()
    assert finding is not None
    assert finding.weight == 0.0


def test_seed_demo_reset_survives_a_graded_tenant():
    import io

    from django.core.management import call_command

    from gradellm.evaluation.models import EvaluationRun
    from gradellm.submissions.models import Submission
    from gradellm.tenancy.models import Tenant

    quiet = io.StringIO()
    call_command("seed_demo", "--tenant", "reset-demo", stdout=quiet)
    seeded = Submission.objects.filter(tenant__slug="reset-demo").get()
    stale_run = create_run(submission=seeded)

    call_command("seed_demo", "--tenant", "reset-demo", "--reset", stdout=quiet)

    tenant = Tenant.objects.get(slug="reset-demo")
    assert Submission.objects.filter(tenant=tenant).count() == 1
    assert not EvaluationRun.objects.filter(pk=stale_run.pk).exists()


def test_judge_feedback_cites_the_evidence_the_judge_named(submission, rubric, settings):
    from gradellm.core.enums import EvidenceKind

    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    judgments = Evidence.objects.filter(run=run, kind=EvidenceKind.JUDGMENT)
    named = {
        key
        for judgment in judgments
        for reference in (judgment.artifacts or {}).get("citations") or []
        for key in Evidence.objects.filter(run=run).values_list("key", flat=True)
        if key and key in str(reference)
    }
    if not named:
        pytest.skip("this judge cited nothing resolvable in this run")

    judge_items = [
        item
        for item in FeedbackItem.objects.filter(run=run)
        if any(c.get("key", "").startswith("judge.") for c in item.citations)
    ]
    assert judge_items, "expected some judge-derived feedback"

    resolved = [
        item
        for item in judge_items
        if any(not c.get("key", "").startswith("judge.") for c in item.citations)
    ]
    assert resolved, (
        "judge feedback cites only the judgment; the keys the judge named "
        f"({sorted(named)[:3]}) were not resolved back to their evidence"
    )

    for item in resolved:
        assert any(c.get("key", "").startswith("judge.") for c in item.citations)


def test_a_sentence_only_cites_evidence_it_is_actually_about():
    from gradellm.core.enums import EvidenceKind, Modality
    from gradellm.feedback.generator import _cite

    def row(key, summary, modality=Modality.EXECUTION, pk=1):
        item = Evidence(key=key, summary=summary, modality=modality, kind=EvidenceKind.METRIC)
        item.pk = pk
        return item

    judgment = row("judge.documentation", "verdict", Modality.JUDGE, pk=99)
    judgment.artifacts = {"citations": ["tests.all_passed", "doc.word_count"]}

    evidence = [
        row("tests.all_passed", "All 4 tests passed.", pk=1),
        row("doc.word_count", "The README is too short to explain the design.", pk=2),
        judgment,
    ]

    cited = [
        c["key"]
        for c in _cite("The README is too short to explain the design.", judgment, evidence)
    ]

    assert "doc.word_count" in cited
    assert (
        "tests.all_passed" not in cited
    ), "a passing test suite says nothing about the length of a README"
    assert cited[-1] == "judge.documentation"


def test_a_judge_citing_a_key_that_does_not_exist_invents_nothing():
    from gradellm.core.enums import EvidenceKind, Modality
    from gradellm.feedback.generator import _cite

    judgment = Evidence(
        key="judge.correctness",
        summary="v",
        modality=Modality.JUDGE,
        kind=EvidenceKind.JUDGMENT,
    )
    judgment.pk = 99
    judgment.artifacts = {"citations": ["tests.a_key_no_worker_ever_emitted"]}

    cited = _cite("Something nothing measured.", judgment, [judgment])

    assert [c["key"] for c in cited] == ["judge.correctness"]


def test_the_same_sentence_from_two_judges_becomes_one_better_cited_item():
    from gradellm.core.enums import Modality
    from gradellm.feedback.generator import _deduplicate

    def item(criterion_key, citation_key, modality):
        return FeedbackItem(
            sentiment=FeedbackItem.Sentiment.STRENGTH,
            body="All 4 tests passed.",
            citations=[{"key": citation_key, "modality": modality}],
            importance=0.5,
        )

    merged = _deduplicate(
        [
            item("correctness", "tests.all_passed", Modality.EXECUTION),
            item("quality", "judge.quality", Modality.JUDGE),
        ]
    )

    assert len(merged) == 1
    keys = [c["key"] for c in merged[0].citations]
    assert set(keys) == {"tests.all_passed", "judge.quality"}
    assert keys[0] == "tests.all_passed"
