from __future__ import annotations

import os

import pytest

from gradellm.agents.backend import PROBE_DIR, SandboxSessionBackend
from gradellm.agents.checkpoints import build_checkpointer
from gradellm.agents.harness import AgentHarness
from gradellm.agents.subagents import CORRECTNESS, DOCUMENTATION, SECURITY, SPECIALISTS
from gradellm.core.exceptions import TransientError
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox
from tests.test_agents import SUBMISSION_FILES, ScriptedChatModel

BRIEF = (
    "Investigate whether this submission is correct. Delegate to the reviewers "
    "named in the brief and report what you find."
)


@pytest.fixture
def session():
    sandbox = LocalSandbox()
    with sandbox.create(
        files=SUBMISSION_FILES,
        limits=SandboxLimits(timeout_s=30, memory_mb=512, max_commands=20),
    ) as live:
        yield live


def harness_for(session, model, specialists=None, **kwargs) -> AgentHarness:
    return AgentHarness(
        model=model,
        backend=SandboxSessionBackend(session),
        specialists=specialists if specialists is not None else list(SPECIALISTS),
        checkpointer=build_checkpointer("memory"),
        **kwargs,
    )


class TestToolSurface:
    def test_the_orchestrator_gets_our_sandbox_tools_and_nothing_that_writes(self, session):
        model = ScriptedChatModel()
        harness = harness_for(session, model)

        harness.investigate(BRIEF)

        from gradellm.agents.tools import TOOL_SURFACE

        orchestrator_tools = set(model.bound_tool_sets[0])
        assert orchestrator_tools == {*TOOL_SURFACE, "task"}
        assert not orchestrator_tools & {"write_file", "edit_file", "delete", "execute"}

    def test_the_declared_surface_matches_what_is_actually_bound(self, session):
        model = ScriptedChatModel()
        harness = harness_for(session, model)

        harness.investigate(BRIEF)

        assert harness.tool_names() == sorted(model.bound_tool_sets[0])

    def test_a_harness_with_no_specialists_has_nothing_to_delegate_to(self, session):
        harness = harness_for(session, ScriptedChatModel(), specialists=[])

        assert "task" not in harness.tool_names()

    def test_narrowing_the_reviewers_rebuilds_the_agent(self, session):
        model = ScriptedChatModel(delegate_to=["security"])
        harness = harness_for(session, model)
        built = harness.agent

        harness.set_specialists([SECURITY])
        result = harness.investigate(BRIEF)

        assert harness.agent is not built
        assert [s.name for s in harness.specialists] == ["security"]
        assert [finding["specialist"] for finding in result.findings] == ["security"]

    def test_narrowing_to_the_same_reviewers_keeps_the_agent(self, session):
        harness = harness_for(session, ScriptedChatModel(), specialists=[SECURITY])
        built = harness.agent

        harness.set_specialists([SECURITY])

        assert harness.agent is built

    def test_an_empty_roster_revokes_delegation(self, session):
        harness = harness_for(session, ScriptedChatModel())

        previous = harness.agent
        harness.set_specialists([])

        assert harness.agent is not previous
        assert harness.specialists == []
        assert "task" not in harness.tool_names()

    @pytest.mark.parametrize("names", [[], ["ls"], ["grep"], ["read_file"], ["web_search_exa"]])
    def test_focused_lead_cannot_delegate_or_get_implicit_file_access(self, session, names):
        from gradellm.agents.subagents import from_profile
        from gradellm.graders.models import GraderProfile

        model = ScriptedChatModel()
        harness = harness_for(session, model)
        harness.lead = from_profile(
            GraderProfile(
                slug="specialist",
                harness="focused",
                skills=["read", "web_search"],
                tool_allowlist=names,
            )
        )
        assert harness.tool_names() == names
        harness.investigate(BRIEF)
        assert all(set(bound) == set(names) for bound in model.bound_tool_sets)

    def test_the_harness_graph_is_inspectable(self, session):
        harness = harness_for(session, ScriptedChatModel())

        mermaid = harness.mermaid()

        assert "graph TD" in mermaid
        assert "tools" in mermaid


class TestDelegation:
    def test_each_specialist_reports_separately(self, session):
        model = ScriptedChatModel(delegate_to=["correctness", "security", "documentation"])
        harness = harness_for(session, model)

        result = harness.investigate(BRIEF)

        assert {finding["specialist"] for finding in result.findings} == {
            "correctness",
            "security",
            "documentation",
        }
        assert all(finding["report"].strip() for finding in result.findings)

    def test_a_specialist_is_only_handed_the_tools_it_is_meant_to_have(self, session):
        model = ScriptedChatModel(delegate_to=["security"])
        harness = harness_for(session, model, specialists=[SECURITY])

        harness.investigate(BRIEF)

        reviewer_binds = [tools for tools in model.bound_tool_sets if "task" not in tools]
        assert reviewer_binds, "the reviewer was never bound to any tools"
        for tools in reviewer_binds:
            assert set(tools) == {
                "ls",
                "read_file",
                "glob",
                "grep",
                "list_assets",
                "inspect_asset",
                "read_evidence",
                "read_criterion",
            }
            assert "run_command" not in tools
            assert "run_tests" not in tools

    def test_a_reviewer_with_a_shell_gets_one(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        harness.investigate(BRIEF)

        reviewer_binds = [tools for tools in model.bound_tool_sets if "task" not in tools]
        assert reviewer_binds
        for tools in reviewer_binds:
            assert {"run_command", "write_probe_test"} <= set(tools)

    def test_the_correctness_reviewer_really_runs_the_suite(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        result = harness.investigate(BRIEF)

        commands = [entry for entry in result.transcript if entry["tool"] == "run_command"]
        assert commands, "the reviewer should have executed something"
        assert commands[0]["arguments"]["command"] == "python -m unittest discover -v"
        assert "Ran 1 test" in commands[0]["result"]
        assert "OK" in commands[0]["result"]

    def test_the_documentation_reviewer_reads_the_readme(self, session):
        model = ScriptedChatModel(delegate_to=["documentation"])
        harness = harness_for(session, model, specialists=[DOCUMENTATION])

        result = harness.investigate(BRIEF)

        reads = [entry for entry in result.transcript if entry["tool"] == "read_file"]
        assert reads and "unittest discover" in reads[0]["result"]

    def test_a_probe_file_is_written_into_the_probe_directory_and_nowhere_else(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        harness.investigate(BRIEF)

        listing = session.list_dir(".")
        assert f"{PROBE_DIR}/" in listing
        assert "test_probe.py" not in listing, "the probe must not land beside the submission"
        assert session.read_file("calc.py") == "def add(a, b):\n    return a + b\n"


class TestAuditTrail:
    def test_every_tool_call_is_recorded_in_order(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        result = harness.investigate(BRIEF)

        assert [entry["tool"] for entry in result.transcript] == [
            "run_command",
            "write_file",
        ]
        assert [entry["index"] for entry in result.transcript] == [0, 1]

    def test_a_second_pass_records_only_its_own_calls(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        first = harness.investigate(BRIEF, thread_id="pass-1")
        second = harness.investigate(BRIEF, thread_id="pass-2")

        assert first.transcript and second.transcript
        assert {entry["index"] for entry in first.transcript}.isdisjoint(
            entry["index"] for entry in second.transcript
        )
        assert len(harness.backend.transcript) == len(first.transcript) + len(second.transcript)

    def test_token_usage_is_summed_across_the_whole_pass(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS])

        result = harness.investigate(BRIEF)

        assert result.usage["total_tokens"] > 0
        assert (
            result.usage["total_tokens"]
            == result.usage["input_tokens"] + result.usage["output_tokens"]
        )


class TestLimits:
    def test_a_run_that_exhausts_its_turns_reports_partial_rather_than_failing(self, session):
        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = harness_for(session, model, specialists=[CORRECTNESS], recursion_limit=2)

        result = harness.investigate(BRIEF)

        assert result.truncated is True
        assert any("limit" in note for note in result.notes)
        assert result.summary

    def test_the_sandbox_command_budget_still_binds_the_agent(self, session):
        backend = SandboxSessionBackend(session)
        for _ in range(20):
            backend.execute("true")

        model = ScriptedChatModel(delegate_to=["correctness"])
        harness = AgentHarness(
            model=model,
            backend=backend,
            specialists=[CORRECTNESS],
            checkpointer=build_checkpointer("memory"),
        )
        result = harness.investigate(BRIEF)

        refused = [
            entry
            for entry in result.transcript
            if entry["tool"] == "run_command" and "Command limit reached" in entry["result"]
        ]
        assert refused, "the agent must not be able to spend past the session budget"


@pytest.mark.live
@pytest.mark.skipif(
    not (os.environ.get("OPENROUTER_API_KEY") and os.environ.get("GRADELLM_LIVE_TESTS")),
    reason="set GRADELLM_LIVE_TESTS=1 and OPENROUTER_API_KEY to run live tests",
)
def test_a_real_model_can_call_the_sandbox_tools(session):
    from gradellm.agents.models import resolve_chat_model

    llm = resolve_chat_model(max_tokens=12288)
    harness = harness_for(session, llm, specialists=[CORRECTNESS], recursion_limit=12)

    try:
        result = harness.investigate(
            "List the files in the submission with the ls tool, then run "
            "`python -m unittest discover -v` with run_command and report the "
            "exact exit status you saw."
        )
    except TransientError as exc:
        pytest.skip(f"openrouter unavailable right now: {exc}")

    assert result.transcript, f"the model called no tools; it said: {result.summary[:400]}"
    assert result.usage["total_tokens"] > 0
    assert result.summary.strip()


def test_refreshes_profiles_even_when_slug_is_unchanged(session):
    from dataclasses import replace

    harness = harness_for(session, ScriptedChatModel(), specialists=[SECURITY])
    original = harness.agent
    harness.set_specialists([replace(SECURITY, brief="Only check declared dependencies.")])
    assert harness.agent is not original
