from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from gradellm.configuration.models import AssignmentConfigOverride
from gradellm.core.exceptions import ConfigurationError
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.placement import queue_for_run
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.sandbox.base import ExecResult, sandbox_registry
from gradellm.scoring.aggregator import aggregate_run
from gradellm.tenancy.services import issue_api_key
from gradellm.testing.models import TestCase, TestSuite
from gradellm.testing.worker import DefinedTestWorker
from gradellm.workers.meta import JudgePanelWorker

pytestmark = pytest.mark.django_db


def make_suite(assignment, slug, *, criterion="correctness", points=1, weight=1):
    suite = TestSuite.objects.create(
        tenant=assignment.tenant,
        assignment=assignment,
        slug=slug,
        title=slug,
        criterion_key=criterion,
        weight=weight,
    )
    TestCase.objects.create(
        tenant=assignment.tenant, suite=suite, key="case", command=slug, points=points
    )
    return suite


def test_selected_suites_and_judge_reach_the_runner_and_the_grade(
    settings, monkeypatch, submission, assignment, rubric
):
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "none"}
    correctness = rubric.criteria.get(key="correctness")
    correctness.modality_weights = {"judge": 0.6, "execution": 0.4}
    correctness.save()
    passing = make_suite(assignment, "passing", points=10)
    failing = make_suite(assignment, "failing", weight=3)
    informational = make_suite(assignment, "informational", criterion="")
    make_suite(assignment, "excluded")
    run = create_run(
        submission=submission,
        options={
            "workers": ["tests.defined", "judge.panel"],
            "judges": ["heuristic"],
            "test_suite_ids": [str(s.pk) for s in (passing, failing, informational)],
        },
    )
    assert queue_for_run(run) == "runner"
    assert "provider" not in run.options["sandbox"]

    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "docker"}
    provider = sandbox_registry.get("docker")
    session = MagicMock()
    session.exec.side_effect = lambda command, **kwargs: ExecResult(
        command=command, exit_code=int(command == "failing")
    )
    monkeypatch.setattr(provider, "is_available", lambda: True)
    monkeypatch.setattr(provider, "create", lambda **kwargs: session)
    run = run_evaluation(EvaluationRun.objects.get(pk=run.pk))
    assert [call.args[0] for call in session.exec.call_args_list] == [
        "failing",
        "informational",
        "passing",
    ]
    assert run.evidence.filter(criterion=correctness, judge__startswith="heuristic").exists()
    ctx = SimpleNamespace(run_id=run.pk, criterion=correctness)
    facts = JudgePanelWorker()._facts(ctx, correctness.key)
    assert {fact["key"] for fact in facts} == {
        "tests.defined.pass_ratio.passing",
        "tests.defined.pass_ratio.failing",
    }
    grade = run.criterion_scores.get(criterion=correctness)
    modalities = {row["modality"]: row for row in grade.breakdown["modalities"]}
    assert modalities["execution"]["ratio"] == 0.25
    assert modalities["execution"]["detail"]["scored"] == 2
    assert grade.ratio == pytest.approx(0.6 * modalities["judge"]["ratio"] + 0.4 * 0.25)
    assert grade.points == pytest.approx(grade.ratio * correctness.weight)


def test_missing_selected_suite_holds_the_grade_for_review(assignment, submission):
    suite = make_suite(assignment, "unavailable")
    run = create_run(submission=submission, options={"test_suite_ids": [str(suite.pk)]})
    suite.delete()
    result = aggregate_run(run)
    assert result.needs_human_review
    assert any("test suites returned no results" in reason for reason in result.review_reasons)


def test_suite_changes_invalidate_grading_cache(assignment):
    suite = make_suite(assignment, "changed")
    before = suite.fingerprint_payload()
    for field, value in [
        ("criterion_key", "quality"),
        ("weight", 2),
        ("stop_on_failure", True),
        ("environment", {"TOKEN": "example-private-value"}),
    ]:
        setattr(suite, field, value)
        assert before != suite.fingerprint_payload()
        before = suite.fingerprint_payload()
    assert "example-private-value" not in str(before)
    case = suite.cases.get()
    for field, value in [("hidden", True), ("is_active", False), ("timeout_s", 10)]:
        setattr(case, field, value)
        case.save()
        assert before != suite.fingerprint_payload()
        before = suite.fingerprint_payload()


def grader(tenant):
    _, token = issue_api_key(
        tenant=tenant,
        name="grader",
        scopes=["rubric.read", "submission.read", "run.execute", "run.read"],
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def test_non_author_guided_run_pins_active_suites_and_rejects_edits(
    tenant, assignment, submission, monkeypatch
):
    suite = make_suite(assignment, "first")
    case = suite.cases.get()
    case.command = "original-private-command"
    case.save()
    client = grader(tenant)
    payload = {"submission": str(submission.pk), "grading_request_id": uuid4().hex}
    response = client.post("/api/v1/runs/", payload, format="json")
    assert response.status_code == 202, response.content
    run = EvaluationRun.objects.get(pk=response.json()["run"]["id"])
    assert run.options["test_suite_ids"] == [str(suite.pk)]
    assert "original-private-command" not in str(run.options)
    worker = DefinedTestWorker()
    ctx = SimpleNamespace(run_id=run.pk, asset=None, criterion=None)
    make_suite(assignment, "added-later")
    assert worker._suites(ctx) == [suite]
    case.expected_exit_code = 4
    case.save()
    session = MagicMock(side_effect=AssertionError("a changed test must not run"))
    monkeypatch.setattr("gradellm.sandbox.providers.session_for_worker", session)
    evidence = worker.builder(ctx)
    result = worker.run(ctx, evidence)
    session.assert_not_called()
    assert not result.cacheable
    assert [draft.key for draft in evidence.drafts] == ["tests.defined.changed"]


@pytest.mark.parametrize("provider", ["none", "disabled", ""])
def test_explicit_sandbox_disable_applies_to_both_options_and_admission(
    tenant, assignment, submission, provider
):
    suite = make_suite(assignment, "selected")
    AssignmentConfigOverride.objects.create(
        tenant=tenant,
        assignment=assignment,
        payload={"sandbox": {"provider": provider}},
    )
    url = f"/api/v1/assignments/{assignment.pk}/grading-options/"
    result = grader(tenant).get(url, {"rubric": assignment.default_rubric_id})
    assert result.status_code == 200, result.content
    assert result.json()["tests_enabled"] is False
    with pytest.raises(ConfigurationError, match="disabled"):
        create_run(submission=submission, options={"test_suite_ids": [str(suite.pk)]})


def test_panel_off_requires_at_least_one_scoring_suite(tenant, assignment, rubric, submission):
    AssignmentConfigOverride.objects.create(
        tenant=tenant,
        assignment=assignment,
        payload={"grading": {"excluded_workers": ["judge.panel"]}},
    )
    suite = make_suite(assignment, "tests")
    client = grader(tenant)
    url = f"/api/v1/assignments/{assignment.pk}/grading-options/"
    settings = client.get(url, {"rubric": rubric.pk}).json()
    assert settings["panel_enabled"] is False
    assert settings["suites"][0]["can_score"] is False
    payload = {"submission": str(submission.pk), "grading_request_id": uuid4().hex}
    rejected = client.post("/api/v1/runs/", payload, format="json")
    assert rejected.status_code == 400
    assert not EvaluationRun.objects.filter(submission=submission).exists()
    rubric.criteria.filter(key="correctness").update(modality_weights={"execution": 1})
    assert client.get(url, {"rubric": rubric.pk}).json()["suites"][0]["can_score"]
    accepted = client.post("/api/v1/runs/", payload, format="json")
    assert accepted.status_code == 202, accepted.content
    assert accepted.json()["run"]["options"]["test_suite_ids"] == [str(suite.pk)]


@pytest.mark.parametrize(
    ("key", "reason"),
    [
        ("tests.defined.blocked.requirements", "blocking instructor test failed"),
        ("tests.defined.changed", "selected test suite changed"),
    ],
)
def test_incomplete_or_blocked_suites_hold_the_grade(tenant, submission, rubric, key, reason):
    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    Evidence.objects.create(
        tenant=tenant,
        run=run,
        producer="tests.defined",
        key=key,
        kind="violation",
        modality="execution",
    )
    result = aggregate_run(run)
    assert result.needs_human_review
    assert any(reason in detail for detail in result.review_reasons)
