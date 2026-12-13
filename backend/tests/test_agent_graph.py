from __future__ import annotations

import json
import os

import pytest

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.agents.checkpoints import build_checkpointer
from gradellm.agents.graph import (
    GraphRuntime,
    after_critique,
    after_gather,
    build_evaluation_graph,
    graph_structure,
)
from gradellm.agents.harness import AgentHarness
from gradellm.agents.judge import LangGraphJudge
from gradellm.agents.state import commands_run, initial_state, total_tokens
from gradellm.agents.subagents import SPECIALISTS
from gradellm.core.exceptions import JudgeError, TransientError
from gradellm.judges.base import JudgeRequest
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox
from tests.test_agents import DEFAULT_VERDICT, SUBMISSION_FILES, ScriptedChatModel

PLAN = {
    "questions": ["Does the test suite pass?", "Does add() handle negatives?"],
    "specialists": ["correctness"],
}


def make_request(**overrides) -> JudgeRequest:
    fields = {
        "criterion_key": "correctness",
        "criterion_title": "Correctness",
        "criterion_description": "The code runs and behaves as specified.",
        "max_score": 40.0,
        "instructions": "Build a calculator with an add() function and tests.",
        "facts": [{"key": "code.lines_total", "summary": "12 lines of Python"}],
        "seed": 7,
    }
    fields.update(overrides)
    return JudgeRequest(**fields)


@pytest.fixture
def session():
    sandbox = LocalSandbox()
    with sandbox.create(
        files=SUBMISSION_FILES,
        limits=SandboxLimits(timeout_s=30, memory_mb=512, max_commands=20),
    ) as live:
        yield live


def runtime_for(session, model, *, max_reflections: int = 1, **kwargs) -> GraphRuntime:
    harness = None
    if session is not None:
        harness = AgentHarness(
            model=model,
            backend=SandboxSessionBackend(session),
            specialists=list(SPECIALISTS),
            checkpointer=build_checkpointer("memory"),
        )
    return GraphRuntime(llm=model, harness=harness, max_reflections=max_reflections, **kwargs)


def run_graph(runtime, request=None, **compile_kwargs):
    compiled = build_evaluation_graph(runtime, **compile_kwargs)
    state = compiled.invoke(
        initial_state(
            request or make_request(),
            max_reflections=runtime.max_reflections,
            sandbox_available=runtime.harness is not None,
        ),
        {"configurable": {"thread_id": "test"}},
    )
    return compiled, state


class TestShape:
    def test_the_graph_has_the_nodes_it_claims(self, session):
        compiled = build_evaluation_graph(runtime_for(session, ScriptedChatModel()))

        structure = graph_structure(compiled)

        assert structure["nodes"] == [
            "critique",
            "gather",
            "investigate",
            "plan",
            "reflect",
            "verdict",
        ]

    def test_the_reflection_loop_is_a_real_cycle(self, session):
        compiled = build_evaluation_graph(runtime_for(session, ScriptedChatModel()))

        edges = graph_structure(compiled)["edges"]

        assert "critique->reflect" in edges
        assert "reflect->investigate" in edges
        assert "investigate->critique" in edges

    def test_the_graph_renders_as_mermaid_for_the_evidence_trail(self, session):
        compiled = build_evaluation_graph(runtime_for(session, ScriptedChatModel()))

        mermaid = graph_structure(compiled)["mermaid"]

        assert "graph TD" in mermaid
        for node in ("plan", "gather", "investigate", "critique", "reflect", "verdict"):
            assert node in mermaid

    @pytest.mark.parametrize(
        ("available", "expected"), [(True, "investigate"), (False, "verdict")]
    )
    def test_gather_routes_on_whether_anything_can_be_run(self, available, expected):
        assert after_gather({"sandbox_available": available}) == expected

    @pytest.mark.parametrize(
        ("critique", "reflections", "budget", "expected"),
        [
            ({"accepted": True}, 0, 1, "verdict"),
            ({"accepted": False}, 0, 1, "reflect"),
            ({"accepted": False}, 1, 1, "verdict"),
            ({"accepted": False}, 0, 0, "verdict"),
            ({}, 0, 1, "verdict"),
        ],
    )
    def test_the_critique_edge_always_terminates(self, critique, reflections, budget, expected):
        state = {
            "critique": critique,
            "reflections": reflections,
            "max_reflections": budget,
        }
        assert after_critique(state) == expected


class TestFullRun:
    def test_two_organizations_can_use_the_same_checkpoint_name(self, monkeypatch):
        from contextlib import contextmanager

        saver = build_checkpointer("memory")

        @contextmanager
        def shared_store(kind):
            yield saver, {"kind": "memory"}

        monkeypatch.setattr("gradellm.agents.judge.open_checkpointer", shared_store)
        judge = LangGraphJudge(llm=ScriptedChatModel())
        for organization in ("school-a", "school-b"):
            judge.run_graph(
                make_request(tenant_slug=organization), session=None, thread_id="review"
            )
        threads = {item.config["configurable"]["thread_id"] for item in saver.list(None)}
        assert len(threads) == 2

    def test_every_node_contributes_to_the_final_state(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        _, state = run_graph(runtime_for(session, model))

        assert state["plan"] == PLAN["questions"]
        assert state["specialists"] == ["correctness"]
        assert state["recon"]["test_markers"] == ["pyproject.toml"]
        assert {finding["source"] for finding in state["findings"]} == {
            "correctness",
            "orchestrator",
        }
        assert state["critique"]["accepted"] is True
        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]

    def test_the_steps_ran_in_the_order_the_graph_declares(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        run_graph(runtime_for(session, model))

        ordered = [role for role in model.roles_seen if role in {"plan", "critique", "verdict"}]
        assert ordered == ["plan", "critique", "verdict"]

    def test_the_investigation_really_executed_the_submission(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        _, state = run_graph(runtime_for(session, model))

        assert commands_run(state) == 1
        command = next(entry for entry in state["transcript"] if entry["tool"] == "run_command")
        assert "Ran 1 test" in command["result"]

    def test_the_deterministic_reconnaissance_is_recorded_before_any_agent_runs(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        _, state = run_graph(runtime_for(session, model))

        assert state["transcript"][0]["tool"] == "ls"
        assert state["recon"]["doc_markers"] == ["README.md"]

    def test_token_usage_is_accumulated_across_every_model_call(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        _, state = run_graph(runtime_for(session, model))

        assert total_tokens(state) > 0
        assert len(state["usage"]) >= 4

    def test_running_without_isolation_is_said_out_loud(self, session):
        model = ScriptedChatModel(plan=PLAN)

        _, state = run_graph(runtime_for(session, model))

        assert any("does not isolate" in note for note in state["notes"])

    def test_two_identical_runs_agree(self, session):
        first_model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])
        second_model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        _, first = run_graph(runtime_for(session, first_model))
        _, second = run_graph(runtime_for(session, second_model))

        assert first["verdict"] == second["verdict"]
        assert first["plan"] == second["plan"]
        assert first["specialists"] == second["specialists"]
        assert [entry["tool"] for entry in first["transcript"]] == [
            entry["tool"] for entry in second["transcript"]
        ]


class TestDegradation:
    def test_a_planner_that_answers_in_prose_gets_a_default_plan(self, session):
        model = ScriptedChatModel(plan=None)

        _, state = run_graph(runtime_for(session, model))

        assert len(state["plan"]) == 3
        assert any("default plan" in note for note in state["notes"])
        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]

    def test_without_a_sandbox_the_graph_skips_straight_to_the_verdict(self):
        model = ScriptedChatModel(plan=PLAN)

        _, state = run_graph(runtime_for(None, model))

        assert state["findings"] == []
        assert state["transcript"] == []
        assert any("No sandbox was available" in note for note in state["notes"])
        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]
        assert "critique" not in model.roles_seen

    def test_a_malformed_verdict_is_repaired_once(self, session):
        model = ScriptedChatModel(
            plan=PLAN,
            verdicts=["I would give this about 30 out of 40.", json.dumps(DEFAULT_VERDICT)],
        )

        _, state = run_graph(runtime_for(session, model))

        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]
        assert any("repair" in note for note in state["notes"])

    def test_a_verdict_that_never_parses_is_an_error_not_a_zero(self, session):
        model = ScriptedChatModel(plan=PLAN, verdicts=["about thirty", "still thirty-ish"])

        _, state = run_graph(runtime_for(session, model))

        assert state["verdict"] == {}
        assert any("no parseable verdict" in note for note in state["notes"])

        judge = LangGraphJudge(llm=model)
        with pytest.raises(JudgeError, match="no verdict"):
            judge.verdict_from(
                type("Run", (), {"state": state, "structure": {}, "checkpointer": {}})(),
                make_request(),
            )

    def test_an_unreadable_critique_does_not_stall_the_graph(self, session):
        model = ScriptedChatModel(plan=PLAN, critiques=[{"nonsense": True}])

        _, state = run_graph(runtime_for(session, model))

        assert any("no usable judgement" in note for note in state["notes"])
        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]


class TestReflection:
    def test_a_rejected_investigation_goes_round_again(self, session):
        model = ScriptedChatModel(
            plan=PLAN,
            delegate_to=["correctness"],
            critiques=[
                {"accepted": False, "gaps": ["Nobody checked negative inputs."]},
                {"accepted": True, "gaps": []},
            ],
        )

        _, state = run_graph(runtime_for(session, model, max_reflections=1))

        assert state["reflections"] == 1
        assert "Nobody checked negative inputs." in state["plan"]
        assert len([f for f in state["findings"] if f["source"] == "orchestrator"]) == 2
        assert commands_run(state) == 2

    def test_the_reflection_budget_is_respected(self, session):
        model = ScriptedChatModel(
            plan=PLAN,
            delegate_to=["correctness"],
            critiques=[{"accepted": False, "gaps": ["More."]}] * 4,
        )

        _, state = run_graph(runtime_for(session, model, max_reflections=0))

        assert state["reflections"] == 0
        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]

    def test_a_run_that_reflects_says_so_in_its_notes(self, session):
        model = ScriptedChatModel(
            plan=PLAN,
            delegate_to=["correctness"],
            critiques=[{"accepted": False, "gaps": ["More."]}, {"accepted": True}],
        )

        _, state = run_graph(runtime_for(session, model))

        assert any("rejected the first pass" in note for note in state["notes"])


class TestResumability:
    def test_an_interrupted_run_resumes_where_it_stopped(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])
        runtime = runtime_for(session, model)
        compiled = build_evaluation_graph(
            runtime,
            checkpointer=build_checkpointer("memory"),
            interrupt_before=["verdict"],
        )
        config = {"configurable": {"thread_id": "resume-me"}}

        paused = compiled.invoke(initial_state(make_request(), sandbox_available=True), config)

        assert paused["verdict"] == {}
        assert paused["findings"], "the investigation should already have happened"
        investigated = commands_run(paused)

        resumed = compiled.invoke(None, config)

        assert resumed["verdict"]["score"] == DEFAULT_VERDICT["score"]
        assert commands_run(resumed) == investigated
        assert model.roles_seen.count("plan") == 1

    def test_without_a_checkpointer_there_is_nothing_to_resume_from(self, session):
        model = ScriptedChatModel(plan=PLAN)
        compiled = build_evaluation_graph(runtime_for(session, model), checkpointer=None)

        state = compiled.invoke(initial_state(make_request(), sandbox_available=True))

        assert state["verdict"]["score"] == DEFAULT_VERDICT["score"]
        assert compiled.checkpointer is None


class TestJudge:
    def test_a_sandboxed_verdict_carries_its_own_audit_trail(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])
        judge = LangGraphJudge(llm=model)
        request = make_request()

        verdict, transcript = judge.judge_with_sandbox(request, session)

        assert verdict.score == DEFAULT_VERDICT["score"]
        assert verdict.max_score == 40.0
        assert transcript, "a verdict with no transcript cannot be re-run by a human"
        assert verdict.raw["commands_run"] == 1
        assert verdict.raw["specialists"] == ["correctness"]
        assert verdict.raw["graph"] == [
            "critique",
            "gather",
            "investigate",
            "plan",
            "reflect",
            "verdict",
        ]
        assert verdict.raw["checkpointer"]["kind"] == "memory"

    def test_having_run_the_code_raises_confidence(self, session):
        model = ScriptedChatModel(plan=PLAN, delegate_to=["correctness"])

        verdict, _ = LangGraphJudge(llm=model).judge_with_sandbox(make_request(), session)

        assert verdict.confidence > DEFAULT_VERDICT["confidence"]

    def test_a_reading_only_verdict_says_so_and_is_less_confident(self):
        model = ScriptedChatModel(plan=PLAN)

        verdict = LangGraphJudge(llm=model).judge(make_request())

        assert verdict.reasoning.startswith("[No sandbox was available")
        assert verdict.confidence <= 0.6

    def test_the_verdict_records_which_model_formed_it(self, session):
        model = ScriptedChatModel(plan=PLAN)

        verdict, _ = LangGraphJudge(llm=model).judge_with_sandbox(make_request(), session)

        assert verdict.model == "ScriptedChatModel"

    def test_the_score_is_clamped_to_the_criterion(self, session):
        over = {**DEFAULT_VERDICT, "score": 400}
        model = ScriptedChatModel(plan=PLAN, verdicts=[json.dumps(over)])

        verdict, _ = LangGraphJudge(llm=model).judge_with_sandbox(make_request(), session)

        assert verdict.score == 40.0

    def test_the_run_notes_end_up_in_the_reasoning(self, session):
        model = ScriptedChatModel(plan=PLAN)

        verdict, _ = LangGraphJudge(llm=model).judge_with_sandbox(make_request(), session)

        assert "Run notes:" in verdict.reasoning

    def test_provider_side_schema_enforcement_is_used_when_asked_for(self, session):
        model = ScriptedChatModel(plan=PLAN)
        judge = LangGraphJudge(llm=model)
        judge.use_structured_output = True

        verdict, _ = judge.judge_with_sandbox(make_request(), session)

        assert verdict.score == DEFAULT_VERDICT["score"]
        assert not any("could not enforce" in note for note in verdict.raw["notes"])

    def test_a_model_that_cannot_enforce_the_schema_falls_back_and_says_so(self, session):
        class NoSchema(ScriptedChatModel):
            def with_structured_output(self, schema, **kwargs):
                raise NotImplementedError("this model has no structured output")

        judge = LangGraphJudge(llm=NoSchema(plan=PLAN))
        judge.use_structured_output = True

        verdict, _ = judge.judge_with_sandbox(make_request(), session)

        assert verdict.score == DEFAULT_VERDICT["score"]
        assert any("could not enforce" in note for note in verdict.raw["notes"])


@pytest.mark.live
@pytest.mark.skipif(
    not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("GRADELLM_LIVE_TESTS")),
    reason="set GRADELLM_LIVE_TESTS=1 and OPENROUTER_API_KEY to run live tests",
)
class TestLive:
    def test_the_graph_grades_a_real_submission_with_a_real_model(self, session):
        judge = LangGraphJudge()
        judge.recursion_limit = 12

        try:
            verdict, transcript = judge.judge_with_sandbox(make_request(), session)
        except TransientError as exc:
            pytest.skip(f"openrouter unavailable right now: {exc}")

        assert 0 <= verdict.score <= 40
        assert 0 <= verdict.confidence <= 1
        assert verdict.reasoning.strip(), "a verdict with no reasoning is not auditable"
        assert verdict.tokens_used > 0
        assert transcript, "the agent reached a verdict without looking at anything"
        assert verdict.raw["graph"]

    def test_a_live_run_without_a_sandbox_still_produces_a_verdict(self):
        judge = LangGraphJudge()
        request = make_request(
            excerpts=[
                {
                    "path": "calc.py",
                    "language": "python",
                    "content": "def add(a, b):\n    return a + b\n",
                }
            ]
        )

        try:
            verdict = judge.judge(request)
        except TransientError as exc:
            pytest.skip(f"openrouter unavailable right now: {exc}")

        assert verdict.reasoning.startswith("[No sandbox was available")
        assert verdict.confidence <= 0.6


@pytest.mark.django_db
def test_named_lead_delegates_only_to_the_configured_specialists(session, tenant):
    from gradellm.agents.subagents import DOCUMENTATION
    from gradellm.graders.models import GraderProfile
    from gradellm.tools.actions import ToolContext

    for slug, brief in [
        ("lead", "Organize the investigation and report the findings."),
        ("docs-reader", DOCUMENTATION.brief),
    ]:
        GraderProfile.objects.create(
            tenant=tenant,
            slug=slug,
            title=slug,
            description=brief,
            brief=brief,
            skills=["read"],
        )

    team = {"lead_profile": "lead", "subagents": ["docs-reader"], "max_reflections": 0}
    model = ScriptedChatModel(plan=PLAN, delegate_to=["docs-reader"])
    judge = LangGraphJudge(llm=model)
    request = make_request(tenant_slug=tenant.slug)
    context = ToolContext(session=session, extra={"team": team})
    verdict, _ = judge.judge_with_sandbox(request, session, context)
    assert verdict.raw["specialists"] == ["docs-reader"]
    assert "documentation" in model.roles_seen
    assert "task" in model.bound_tool_sets[0]
    assert all("run_command" not in tools for tools in model.bound_tool_sets)

    GraderProfile.objects.filter(tenant=tenant, slug="lead").update(is_active=False)
    with pytest.raises(JudgeError, match="no longer active"):
        judge.judge_with_sandbox(request, session, context)
