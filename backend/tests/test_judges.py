from __future__ import annotations

import pytest

from gradellm.core.enums import EvidenceKind
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.gateway.transports.anthropic import has_credentials
from gradellm.judges.base import BaseJudge, judge_registry, resolve_judges


class _UnavailableJudge(BaseJudge):
    name = "test-unavailable"
    version = "0.0.1"
    model = "test-model"

    def is_available(self) -> bool:
        return False


@pytest.fixture
def unavailable_judge():
    judge = _UnavailableJudge()
    judge_registry.register(judge.name, judge, version=judge.version)
    yield judge
    judge_registry.unregister(judge.name)


def test_a_judge_with_no_credentials_is_left_out_of_the_panel(unavailable_judge):
    selection = resolve_judges(["test-unavailable", "heuristic"])

    assert selection.selected == ["heuristic"]
    assert selection.unavailable == ["test-unavailable"]
    assert selection.degraded


def test_an_unregistered_judge_is_reported_rather_than_raising():
    selection = resolve_judges(["nonexistent-vendor"])

    assert not selection.selected
    assert selection.unavailable == ["nonexistent-vendor"]


def test_duplicate_judges_do_not_double_vote():
    assert resolve_judges(["openrouter", "openrouter"]).unavailable in ([], ["openrouter"])
    assert len(resolve_judges(["openrouter", "openrouter"]).selected) <= 1


def test_failed_probes_do_not_expose_private_details_or_authorize_calls(unavailable_judge):
    from gradellm.judges.base import judge_availability

    unavailable_judge.is_available = lambda: (False, "provider paused")
    assert not resolve_judges([unavailable_judge.name]).selected

    def failed_probe():
        raise RuntimeError("private connection details")

    unavailable_judge.is_available = failed_probe
    available, reason = judge_availability(unavailable_judge)
    assert not available
    assert "private" not in reason
    assert not resolve_judges([unavailable_judge.name]).selected


def test_a_panel_of_available_judges_is_left_alone():
    selection = resolve_judges(["heuristic"])

    assert selection.selected == ["heuristic"]
    assert not selection.degraded


def test_fallback_can_be_declined(unavailable_judge):
    selection = resolve_judges(["test-unavailable"], fallback=None)

    assert selection.selected == []
    assert selection.unavailable == ["test-unavailable"]


def test_judges_are_available_by_default():
    class PlainJudge(BaseJudge):
        name = "test-plain"

    assert PlainJudge().is_available()


class _FakeClient:
    def __init__(self, **kwargs) -> None:
        self.api_key = kwargs.get("api_key")
        self.auth_token = kwargs.get("auth_token")
        self.credentials = kwargs.get("credentials")


def test_credentials_are_read_off_the_client_not_the_environment(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

    assert has_credentials(_FakeClient(credentials=object()))
    assert has_credentials(_FakeClient(api_key="sk-test"))
    assert has_credentials(_FakeClient(auth_token="token"))
    assert not has_credentials(_FakeClient())


@pytest.mark.django_db
def test_an_unavailable_judge_requires_review_with_no_substitute(
    submission, rubric, settings, unavailable_judge
):
    settings.GRADELLM = {**settings.GRADELLM, "DEFAULT_JUDGES": ["test-unavailable"]}

    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    notes = Evidence.objects.filter(run=run, key="judge.unavailable")
    assert notes.exists(), "the dropped judge should be visible in the evidence"
    assert "test-unavailable" in notes.first().value["judges"]

    assert run.grade is not None
    assert not Evidence.objects.filter(run=run, kind=EvidenceKind.JUDGMENT).exists()
    assert run.evidence.filter(key="judge.no_verdict").exists()
    assert run.status == "needs_review"


def test_capabilities_reports_which_judges_can_actually_run(unavailable_judge):
    from rest_framework.test import APIClient

    response = APIClient().get("/api/v1/capabilities/")

    assert response.status_code == 200
    by_name = {judge["name"]: judge for judge in response.json()["judges"]}
    assert by_name["test-unavailable"]["available"] is False
    assert by_name["heuristic"]["available"] is True


class TestChoosingJudgesForASandbox:
    def test_a_judge_that_cannot_use_a_sandbox_is_left_out(self):
        from gradellm.judges.base import sandbox_capable

        chosen = sandbox_capable(["claude", "heuristic", "claude-agentic"])

        assert "claude-agentic" in chosen
        assert "claude" not in chosen and "heuristic" not in chosen, (
            "these are registered judges with no judge_with_sandbox, so naming "
            "one in agentic_judges used to reach the call and raise an "
            "AttributeError that was swallowed as an opaque step failure"
        )

    def test_a_judge_that_is_not_registered_at_all_is_left_out(self):
        from gradellm.judges.base import sandbox_capable

        assert sandbox_capable(["no-such-judge"]) == []

    def test_it_says_which_judges_it_dropped_and_why(self):
        from gradellm.evidence.builder import EvidenceBuilder
        from gradellm.judges.base import sandbox_capable

        recorded: list[dict] = []

        class Recorder:
            def observation(self, key, value, *, summary=""):
                recorded.append({"key": key, "value": value, "summary": summary})

        sandbox_capable(["claude", "claude-agentic"], evidence=Recorder())

        assert recorded, "a judge was dropped and nothing said so"
        assert recorded[0]["key"] == "judge.not_sandbox_capable"
        assert "claude" in recorded[0]["value"]["judges"]
        assert EvidenceBuilder is not None

    def test_every_judge_the_defaults_name_can_actually_run_in_one(self):
        from django.conf import settings

        from gradellm.judges.base import sandbox_capable

        configured = settings.GRADELLM.get("AGENTIC_JUDGES") or ["claude-agentic"]

        assert (
            sandbox_capable(configured) == [name for name in configured if name]
        ), f"the shipped AGENTIC_JUDGES default names a judge with no sandbox support: {configured}"


@pytest.mark.parametrize("field", ["score", "confidence"])
@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), "invalid"])
def test_non_numeric_model_output_is_rejected(field, invalid):
    from gradellm.core.exceptions import JudgeError
    from gradellm.judges.base import BaseJudge, JudgeRequest

    request = JudgeRequest(
        criterion_key="design", criterion_title="Design", criterion_description="", max_score=10
    )
    payload = {"score": 5, "confidence": 0.8, field: invalid}
    with pytest.raises(JudgeError):
        BaseJudge().parse_verdict(payload, request)


def test_judge_latency_records_failed_attempts_as_well(monkeypatch):
    from unittest.mock import Mock

    from gradellm.core.exceptions import TransientError
    from gradellm.judges.base import JudgeRequest
    from gradellm.judges.consensus import run_panel
    from gradellm.observability.metrics import judge_latency

    judge = Mock()
    judge.name = "latency-fixture"
    judge.judge.side_effect = TransientError("provider unavailable")
    meter = Mock()
    meter.guard.return_value.allowed = True
    histogram = judge_latency.labels(judge=judge.name)

    def count():
        return next(
            sample.value
            for sample in histogram.collect()[0].samples
            if sample.name.endswith("_count")
        )

    initial = count()
    run_panel([judge], JudgeRequest("design", "Design", "", 10), meter=meter)
    assert count() == initial + 1
    assert meter.record_failure.call_args.kwargs["latency_s"] > 0


@pytest.mark.parametrize(("strategy", "score"), [("min", 2.0), ("max", 9.0), ("mean", 6.0)])
def test_quick_judgment_combines_normalized_panel_scores(strategy, score):
    from unittest.mock import Mock

    from gradellm.judges.base import JudgeRequest, JudgeVerdict
    from gradellm.judges.consensus import run_panel

    panel = []
    for index, (points, maximum) in enumerate([(7, 10), (9, 10), (1, 5)]):
        judge = Mock()
        judge.name = f"judge-{index}"
        judge.judge.return_value = JudgeVerdict(points, maximum, reasoning="test")
        panel.append(judge)

    result = run_panel(panel, JudgeRequest("design", "Design", "", 10), strategy=strategy)
    assert result.score == score
    assert len(result.verdicts) == 3
