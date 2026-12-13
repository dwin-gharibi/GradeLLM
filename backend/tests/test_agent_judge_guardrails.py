from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gradellm.agents.judge import LangGraphJudge
from gradellm.agents.worker import LangGraphAgentWorker
from gradellm.core.enums import EvidenceKind
from gradellm.evaluation.orchestrator import criterion_view
from gradellm.guardrails.base import GuardrailBlocked
from gradellm.judges.base import JudgeError, JudgeRequest, judge_registry
from gradellm.judges.providers.agentic import AgenticJudge
from gradellm.rubrics.models import Check
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox
from gradellm.workers.base import WorkerContext

pytestmark = pytest.mark.django_db


def _req(**overrides) -> JudgeRequest:
    defaults = {
        "criterion_key": "correctness",
        "criterion_title": "Correctness",
        "criterion_description": "Does it work?",
        "max_score": 10.0,
        "excerpts": [{"path": "main.py", "content": "print(1)"}],
        "facts": [],
        "seed": 1,
    }
    defaults.update(overrides)
    return JudgeRequest(**defaults)


def test_agentic_judge_verdict_scoring_confidence_and_guardrail_hooks(monkeypatch):
    hook_calls: list[str] = []

    def fake_pre(text, ctx):
        hook_calls.append("pre")
        return SimpleNamespace(text=text, redacted=False, blocking=None, findings=[])

    def fake_post(resp, ctx):
        hook_calls.append("post")
        return SimpleNamespace(text=resp.text, blocking=None, findings=[])

    monkeypatch.setattr("gradellm.judges.pipeline.run_pre_call", fake_pre)
    monkeypatch.setattr("gradellm.judges.pipeline.run_post_call", fake_post)

    verdict_json = json.dumps(
        {
            "score": 8.0,
            "reasoning": "Tests passed in sandbox.",
            "confidence": 0.8,
            "strengths": ["clean"],
            "weaknesses": [],
            "suggestions": [],
            "citations": ["main.py:1"],
        }
    )
    fake_response = SimpleNamespace(
        stop_reason="end_turn",
        model="claude-test",
        content=[SimpleNamespace(type="text", text=verdict_json)],
        usage=SimpleNamespace(input_tokens=100, output_tokens=50),
    )
    fake_client = SimpleNamespace(
        beta=SimpleNamespace(
            messages=SimpleNamespace(
                tool_runner=lambda **kw: [
                    SimpleNamespace(
                        stop_reason="end_turn",
                        content=[SimpleNamespace(type="text", text="All tests passed.")],
                    )
                ]
            )
        ),
        messages=SimpleNamespace(create=lambda **kw: fake_response),
    )

    judge = AgenticJudge()
    monkeypatch.setattr(judge, "_client", fake_client)

    session = LocalSandbox().create(files={"main.py": b"print(1)\n"}, limits=SandboxLimits())
    try:
        verdict, transcript = judge.judge_with_sandbox(_req(), session)
    finally:
        session.close()

    assert verdict.score == 8.0
    assert verdict.tokens_used == 150
    assert "pre" in hook_calls and "post" in hook_calls


def test_agentic_judge_fails_closed_on_refusal(monkeypatch):
    fake_client = SimpleNamespace(
        beta=SimpleNamespace(
            messages=SimpleNamespace(
                tool_runner=lambda **kw: [SimpleNamespace(stop_reason="refusal", content=[])]
            )
        )
    )
    judge = AgenticJudge()
    monkeypatch.setattr(judge, "_client", fake_client)

    session = LocalSandbox().create(files={"main.py": b"print(1)\n"}, limits=SandboxLimits())
    try:
        with pytest.raises(JudgeError, match="declined"):
            judge.judge_with_sandbox(_req(), session)
    finally:
        session.close()


def test_langgraph_judge_fires_pre_and_post_guardrail_hooks(monkeypatch):
    hook_calls: list[str] = []

    def fake_pre(text, ctx):
        hook_calls.append("pre")
        return SimpleNamespace(text=text, redacted=False, blocking=None, findings=[])

    def fake_post(resp, ctx):
        hook_calls.append("post")
        return SimpleNamespace(
            text=resp.text,
            blocking=SimpleNamespace(summary="blocked by test"),
            findings=[],
        )

    monkeypatch.setattr("gradellm.judges.pipeline.run_pre_call", fake_pre)
    monkeypatch.setattr("gradellm.judges.pipeline.run_post_call", fake_post)

    judge = LangGraphJudge(llm=MagicMock())
    monkeypatch.setattr(
        judge,
        "run_graph",
        lambda req, **kw: SimpleNamespace(
            state={
                "verdict": {"score": 7.0, "reasoning": "ok", "confidence": 0.7},
                "transcript": [],
                "notes": [],
            },
            structure={"nodes": []},
            checkpointer="memory",
        ),
    )

    with pytest.raises(GuardrailBlocked):
        judge.judge(_req())

    assert hook_calls == ["pre", "post"]


def test_langgraph_worker_stops_when_spend_meter_refuses(tenant, rubric, mocker):
    criterion = rubric.criteria.get(key="correctness")
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="lg_budget",
        check_type=Check.CheckType.JUDGE,
        config={"langgraph": True},
    )
    agent = judge_registry.get("langgraph-agentic")
    mocker.patch.object(agent, "is_available", return_value=True)
    sandboxed = mocker.patch.object(agent, "judge_with_sandbox")
    fallback = mocker.patch.object(agent, "judge")
    mocker.patch("gradellm.sandbox.providers.session_for_worker", return_value=None)
    meter = mocker.patch.object(LangGraphAgentWorker, "_meter").return_value
    meter.guard.return_value = SimpleNamespace(allowed=False, reason="daily budget exhausted")

    ctx = WorkerContext(
        run_id="00000000-0000-0000-0000-000000000001",
        tenant_slug=tenant.slug,
        assets=[],
        criteria=[criterion_view(criterion)],
        criterion=criterion_view(criterion),
        config={"langgraph_judges": [agent.name]},
    )
    worker = LangGraphAgentWorker()
    evidence = worker.builder(ctx)
    result = worker.run(ctx, evidence)
    assert result.output["available"] is False
    assert not result.cacheable
    meter.guard.assert_called_once_with(agent.name)
    sandboxed.assert_not_called()
    fallback.assert_not_called()
    errors = [item for item in evidence if item.kind == EvidenceKind.ERROR]
    assert [item.key for item in errors] == ["agent.refused"]
    assert errors[0].value == {"judge": agent.name, "detail": "daily budget exhausted"}
