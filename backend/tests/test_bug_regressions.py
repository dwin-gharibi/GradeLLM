from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.agents.graph import _structured_verdict
from gradellm.agents.worker import LangGraphAgentWorker
from gradellm.evaluation.models import EvaluationRun, EvaluationStep
from gradellm.evaluation.orchestrator import Orchestrator, criterion_view
from gradellm.rubrics.models import Check
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox
from gradellm.scoring.models import JudgeReliability
from gradellm.submissions.models import Learner, Submission
from gradellm.workers.base import WorkerContext

pytestmark = pytest.mark.django_db


def test_judge_panel_worker_uses_calibrated_model_reliability(
    tenant, assignment, rubric, monkeypatch
):
    criterion = rubric.criteria.get(key="correctness")
    JudgeReliability.objects.create(
        tenant=tenant,
        judge="heuristic-v1",
        criterion_key="correctness",
        samples=10,
        mean_absolute_error=0.05,
        reliability=0.95,
    )
    learner = Learner.objects.create(tenant=tenant, display_name="L", email="l@x.edu")
    sub = Submission.objects.create(
        tenant=tenant, assignment=assignment, learner=learner, source="upload"
    )
    run = EvaluationRun.objects.create(tenant=tenant, submission=sub, rubric=rubric)

    captured_reliability: dict = {}

    def fake_run_panel(judges, request, *, strategy, reliability, meter, parallelism):
        assert parallelism == 4
        from gradellm.judges.consensus import ConsensusResult

        captured_reliability.update(reliability)
        return ConsensusResult(
            score=8.0,
            max_score=10.0,
            confidence=0.8,
            disagreement=0.0,
            strategy=strategy,
        )

    from gradellm.workers.meta import JudgePanelWorker

    fake_judge = SimpleNamespace(
        name="heuristic", model="heuristic-v1", is_available=lambda: True
    )
    monkeypatch.setattr(
        JudgePanelWorker,
        "_selection",
        lambda self, ctx: SimpleNamespace(selected=["heuristic"], unavailable=[]),
    )
    monkeypatch.setattr("gradellm.judges.base.judge_registry.get", lambda name: fake_judge)
    monkeypatch.setattr("gradellm.judges.consensus.run_panel", fake_run_panel)

    ctx = WorkerContext(
        run_id=str(run.id),
        tenant_slug=tenant.slug,
        assets=[],
        criteria=[criterion_view(criterion)],
        criterion=criterion_view(criterion),
    )
    JudgePanelWorker().run(ctx, MagicMock())
    assert captured_reliability["heuristic-v1"] == pytest.approx(0.95)


@pytest.mark.parametrize("sandboxed", [True, False])
def test_langgraph_agent_worker_propagates_tenant_slug(tenant, rubric, mocker, sandboxed):
    import uuid

    from gradellm.judges.base import JudgeVerdict, judge_registry

    criterion = rubric.criteria.get(key="correctness")
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="lg_check",
        check_type=Check.CheckType.JUDGE,
        config={"langgraph": True},
    )
    agent = judge_registry.get("langgraph-agentic")
    mocker.patch.object(agent, "is_available", return_value=True)
    verdict = JudgeVerdict(score=8, max_score=criterion.weight, reasoning="ok", model="test")
    review = mocker.patch.object(agent, "judge_with_sandbox", return_value=(verdict, []))
    fallback = mocker.patch.object(agent, "judge", return_value=verdict)
    session = MagicMock(provider="fixture") if sandboxed else None
    mocker.patch("gradellm.sandbox.providers.session_for_worker", return_value=session)
    meter = mocker.patch.object(LangGraphAgentWorker, "_meter").return_value
    meter.guard.return_value = SimpleNamespace(allowed=True)

    run_id = str(uuid.uuid4())
    ctx = WorkerContext(
        run_id=run_id,
        tenant_slug=tenant.slug,
        assets=[],
        criteria=[criterion_view(criterion)],
        criterion=criterion_view(criterion),
        config={"langgraph_judges": [agent.name]},
    )
    worker = LangGraphAgentWorker()
    result = worker.run(ctx, worker.builder(ctx))
    assert result.output["judges"] == 1
    if sandboxed:
        fallback.assert_not_called()
        request, used_session, context = review.call_args.args
        assert used_session is session
        assert context.tenant_slug == tenant.slug
        assert context.run_id == run_id
    else:
        review.assert_not_called()
        (request,) = fallback.call_args.args
    assert request.tenant_slug == tenant.slug
    assert request.run_id == run_id


def test_commit_step_observes_nonzero_duration_and_persist_plan_is_idempotent(
    tenant, assignment, rubric, monkeypatch
):
    learner = Learner.objects.create(tenant=tenant, display_name="L", email="l2@x.edu")
    sub = Submission.objects.create(
        tenant=tenant, assignment=assignment, learner=learner, source="upload"
    )
    run = EvaluationRun.objects.create(tenant=tenant, submission=sub, rubric=rubric)

    orch = Orchestrator(run)
    plan = orch.plan()
    steps1 = orch._persist_plan(plan)
    steps2 = orch._persist_plan(plan)
    assert len(steps1) == len(steps2)
    assert EvaluationStep.objects.filter(run=run).count() == len(steps1)

    observed: list[float] = []
    monkeypatch.setattr(
        "gradellm.evaluation.orchestrator.metrics.step_duration.labels",
        lambda **kw: SimpleNamespace(observe=lambda v: observed.append(v)),
    )
    from gradellm.workers.base import WorkerResult

    orch._commit_step(steps1[0], [], WorkerResult(output={"ok": True}), duration_ms=250)
    assert observed == [0.25]


def test_structured_verdict_extracts_raw_token_usage():
    raw_msg = SimpleNamespace(
        usage_metadata={"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
        response_metadata={"model_name": "claude-test"},
    )
    fake_bound = SimpleNamespace(
        invoke=lambda msgs: {"parsed": {"score": 9.0, "reasoning": "solid"}, "raw": raw_msg}
    )
    fake_llm = SimpleNamespace(with_structured_output=lambda *a, **kw: fake_bound)

    payload, usage, err = _structured_verdict(fake_llm, "sys", "usr")
    assert err == ""
    assert payload["score"] == 9.0
    assert len(usage) == 1
    assert usage[0]["total_tokens"] == 150


def test_sandbox_session_backend_transcript_is_thread_safe():
    import concurrent.futures

    session = LocalSandbox().create(files={"a.txt": b"x"}, limits=SandboxLimits())
    try:
        backend = SandboxSessionBackend(session)
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(backend.record, "t", {"i": i}, "ok") for i in range(40)]
            for fut in futures:
                fut.result()
        assert len(backend.transcript) == 40
        assert sorted(entry["index"] for entry in backend.transcript) == list(range(40))
    finally:
        session.close()
