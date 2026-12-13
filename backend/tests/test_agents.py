from __future__ import annotations

import json

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import Field

from gradellm.agents import register_all
from gradellm.agents.backend import PROBE_DIR, SandboxSessionBackend
from gradellm.agents.checkpoints import build_checkpointer, checkpointer_status
from gradellm.agents.models import (
    DEFAULT_MODEL_SPEC,
    ModelSpec,
    ModelUnavailable,
    backend_available,
    describe_backends,
    resolve_chat_model,
)
from gradellm.agents.subagents import (
    CORRECTNESS,
    DOCUMENTATION,
    SECURITY,
    SPECIALISTS,
    build_subagents,
    select_specialists,
)
from gradellm.agents.tools import TOOL_SURFACE, build_sandbox_tools
from gradellm.core.exceptions import ConfigurationError
from gradellm.judges.base import extract_json
from gradellm.sandbox.base import SandboxLimits
from gradellm.sandbox.providers import LocalSandbox

ROLE_MARKERS: tuple[tuple[str, str], ...] = (
    ("plan investigations", "plan"),
    ("review an investigation", "critique"),
    ("grading one rubric criterion", "verdict"),
    ("coordinating a review", "orchestrator"),
    ("what the submission actually does", "correctness"),
    ("review the source for unsafe patterns", "security"),
    ("what the submission claims about itself", "documentation"),
)

DEFAULT_VERDICT = {
    "score": 32,
    "confidence": 0.8,
    "reasoning": "The suite runs and passes; see [1].",
    "strengths": ["The test suite passes"],
    "weaknesses": ["No edge-case coverage"],
    "suggestions": ["Test the empty input"],
    "citations": ["[1]"],
}


class ScriptedChatModel(BaseChatModel):
    plan: dict | None = Field(default=None)
    critiques: list[dict] = Field(default_factory=list)
    verdicts: list[str] = Field(default_factory=list)
    delegate_to: list[str] = Field(default_factory=lambda: ["correctness"])
    command: str = "python -m unittest discover -v"
    probe_path: str = "test_probe.py"
    roles_seen: list[str] = Field(default_factory=list)
    bound_tool_sets: list[list[str]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "gradellm-scripted"

    def bind_tools(self, tools, **kwargs):
        self.bound_tool_sets.append(sorted(getattr(tool, "name", str(tool)) for tool in tools))
        return self

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda messages: extract_json(self.invoke(messages).content))

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        system = " ".join(
            str(message.content)
            for message in messages
            if getattr(message, "type", "") == "system"
        )
        role = next((role for marker, role in ROLE_MARKERS if marker in system), "unknown")
        turn = sum(1 for message in messages if getattr(message, "type", "") == "ai")
        self.roles_seen.append(role)
        return ChatResult(generations=[ChatGeneration(message=self._reply(role, turn))])

    def _reply(self, role: str, turn: int) -> AIMessage:
        if role == "plan":
            if self.plan is None:
                return _text("I would look at the tests, probably.")
            return _text(json.dumps(self.plan))

        if role == "critique":
            payload = (
                self.critiques.pop(0) if self.critiques else {"accepted": True, "gaps": []}
            )
            return _text(json.dumps(payload))

        if role == "verdict":
            return _text(self.verdicts.pop(0) if self.verdicts else json.dumps(DEFAULT_VERDICT))

        if role == "orchestrator":
            if turn == 0:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "task",
                            "args": {
                                "description": f"Establish what you can about {name}.",
                                "subagent_type": name,
                            },
                            "id": f"call-{name}",
                        }
                        for name in self.delegate_to
                    ],
                    usage_metadata=_usage(30, 10),
                )
            return _text("The reviewers reported; the suite runs and passes.", 50, 12)

        return self._specialist_reply(role, turn)

    def _specialist_reply(self, role: str, turn: int) -> AIMessage:
        if role == "correctness":
            if turn == 0:
                return _call("run_command", {"command": self.command}, "sc-run")
            if turn == 1:
                return _call(
                    "write_probe_test",
                    {"path": self.probe_path, "content": "assert 1 == 1\n"},
                    "sc-write",
                )
            return _text(f"Ran `{self.command}`; it passed.")

        if role == "security":
            if turn == 0:
                return _call("grep", {"pattern": "password", "path": "/"}, "ss-grep")
            return _text("No hard-coded credentials were found.")

        if role == "documentation":
            if turn == 0:
                return _call("read_file", {"file_path": "/README.md"}, "sd-read")
            return _text("The README documents the test command, and it works.")

        return _text("Nothing to report.")


def _text(content: str, input_tokens: int = 20, output_tokens: int = 8) -> AIMessage:
    return AIMessage(content=content, usage_metadata=_usage(input_tokens, output_tokens))


def _call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id}],
        usage_metadata=_usage(25, 9),
    )


def _usage(input_tokens: int, output_tokens: int) -> dict:
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


SUBMISSION_FILES: dict[str, bytes] = {
    "calc.py": b"def add(a, b):\n    return a + b\n",
    "test_calc.py": (
        b"import unittest\n\nfrom calc import add\n\n\n"
        b"class TestAdd(unittest.TestCase):\n"
        b"    def test_add(self):\n"
        b"        self.assertEqual(add(1, 2), 3)\n"
    ),
    "README.md": b"# Calc\n\nRun `python -m unittest discover -v` to test.\n",
    "pyproject.toml": b"[project]\nname = 'calc'\n",
}


@pytest.fixture
def sandbox_session():
    sandbox = LocalSandbox()
    session = sandbox.create(
        files=SUBMISSION_FILES,
        limits=SandboxLimits(timeout_s=30, memory_mb=512, max_commands=15),
    )
    with session:
        yield session


@pytest.fixture
def backend(sandbox_session):
    return SandboxSessionBackend(sandbox_session)


class TestModelResolution:
    def test_a_spec_keeps_the_colons_in_the_model_id(self):
        spec = ModelSpec.parse("openrouter:liquid/lfm-3-1.7b:free")

        assert spec.backend == "openrouter"
        assert spec.model == "liquid/lfm-3-1.7b:free"

    @pytest.mark.parametrize("spec", ["", "claude-sonnet-5", "openrouter:", "mistral:big"])
    def test_an_unusable_spec_is_refused_rather_than_guessed(self, spec):
        with pytest.raises(ModelUnavailable):
            ModelSpec.parse(spec)

    def test_a_missing_credential_makes_the_backend_unavailable(self, monkeypatch):
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

        available, reason = backend_available("openrouter:liquid/lfm-3-1.7b:free")

        assert not available
        assert "OPENROUTER_API_KEY" in reason

    def test_resolution_refuses_rather_than_substituting_a_model(self, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

        with pytest.raises(ModelUnavailable, match="ANTHROPIC_API_KEY"):
            resolve_chat_model("anthropic:claude-sonnet-5")

    def test_an_openrouter_model_is_built_with_a_reasoning_budget(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")

        llm = resolve_chat_model(DEFAULT_MODEL_SPEC, max_tokens=12288, seed=7)

        assert llm.model_name == ModelSpec.parse(DEFAULT_MODEL_SPEC).model
        assert str(llm.openai_api_base).startswith("https://openrouter.ai/api/v1")
        assert llm.max_tokens == 12288
        assert llm.temperature == 0.0
        assert llm.extra_body["reasoning"]["max_tokens"] <= 12288 - 2000

    def test_a_prebuilt_model_passes_straight_through(self):
        llm = ScriptedChatModel()

        assert resolve_chat_model(llm) is llm

    def test_backend_availability_is_reportable(self, monkeypatch):
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)

        by_name = {entry["backend"]: entry for entry in describe_backends()}

        assert by_name["openrouter"]["available"] is True
        assert by_name["anthropic"]["available"] is False


class TestSandboxBackend:
    def test_reads_go_to_the_real_sandbox(self, backend):
        result = backend.read("/calc.py")

        assert result.error is None
        assert "def add" in result.file_data["content"]

    def test_listing_shows_the_submitted_files(self, backend):
        entries = {entry["path"].strip("/") for entry in backend.ls("/").entries}

        assert {"calc.py", "test_calc.py", "README.md"} <= entries

    def test_commands_run_in_the_sandbox_and_report_their_exit_code(self, backend):
        result = backend.execute("python -m unittest discover -v")

        assert result.exit_code == 0
        assert "OK" in result.output

    def test_a_blocked_command_is_refused_by_the_sandbox_not_the_backend(self, backend):
        result = backend.execute("curl https://example.com/solution.py")

        assert result.exit_code == 126
        assert "network access is disabled" in result.output

    def test_the_command_budget_is_shared_and_finite(self, sandbox_session):
        backend = SandboxSessionBackend(sandbox_session)

        outcomes = [backend.execute("true").exit_code for _ in range(16)]

        assert outcomes[-1] == 124, "the sandbox should stop granting commands"
        assert sandbox_session.commands_run == 15

    def test_writing_to_the_submission_is_refused(self, backend):
        result = backend.write("/calc.py", "def add(a, b):\n    return 0\n")

        assert result.error and "refused" in result.error
        assert "return a + b" in backend.read("/calc.py").file_data["content"]

    def test_editing_and_deleting_the_submission_are_refused_too(self, backend):
        assert "refused" in (backend.edit("/calc.py", "a + b", "0").error or "")
        assert "refused" in (backend.delete("/calc.py").error or "")

    def test_writing_inside_the_probe_directory_is_allowed(self, backend):
        result = backend.write(f"/{PROBE_DIR}/test_edges.py", "assert True\n")

        assert result.error is None
        assert backend.execute(f"cat {PROBE_DIR}/test_edges.py").exit_code == 0

    def test_every_operation_is_recorded_for_the_audit_trail(self, backend):
        backend.ls("/")
        backend.read("/calc.py")
        backend.execute("echo hello")

        tools = [entry["tool"] for entry in backend.transcript]
        assert tools == ["ls", "read_file", "run_command"]
        assert all(
            entry["index"] == position for position, entry in enumerate(backend.transcript)
        )

    def test_a_failed_operation_is_recorded_as_failed(self, backend):
        backend.read("/does-not-exist.py")

        assert backend.transcript[-1]["ok"] is False


class TestTools:
    def test_the_tool_surface_is_what_it_claims(self, backend):
        from gradellm.agents.tools import READ_ONLY_FS_TOOLS

        ours = {tool.name for tool in build_sandbox_tools(backend)}

        assert ours | set(READ_ONLY_FS_TOOLS) == set(TOOL_SURFACE)
        assert set(READ_ONLY_FS_TOOLS) - ours == set(READ_ONLY_FS_TOOLS)

    def test_every_tool_we_build_is_one_the_registry_describes(self, backend):
        from gradellm.tools.base import tool_registry

        registered = {spec.name for spec in tool_registry.all()}
        ours = {tool.name for tool in build_sandbox_tools(backend)}

        assert ours <= registered, f"undeclared tool(s): {sorted(ours - registered)}"

    def test_every_tool_has_a_description_a_model_can_act_on(self, backend):
        for tool in build_sandbox_tools(backend):
            assert len(tool.description or "") > 80, tool.name

    def test_run_command_executes_and_returns_the_output(self, backend):
        tool = _tool(backend, "run_command")

        output = tool.invoke({"command": "echo graded"})

        assert "graded" in output
        assert "exit=0" in output

    def test_write_probe_test_confines_a_bare_path_to_the_probe_directory(self, backend):
        tool = _tool(backend, "write_probe_test")

        message = tool.invoke({"path": "test_edges.py", "content": "assert True\n"})

        assert message.startswith(f"wrote /{PROBE_DIR}/test_edges.py")
        assert backend.execute(f"test -f {PROBE_DIR}/test_edges.py").exit_code == 0

    def test_a_traversing_probe_path_is_refused_with_an_explanation(self, backend):
        tool = _tool(backend, "write_probe_test")

        message = tool.invoke({"path": "../../etc/passwd", "content": "x\n"})

        assert message.startswith("error: refused")
        assert backend.transcript[-1]["ok"] is False

    def test_a_probe_path_cannot_climb_back_into_the_submission(self, backend):
        tool = _tool(backend, "write_probe_test")

        message = tool.invoke(
            {"path": "../calc.py", "content": "def add(a, b):\n    return 0\n"}
        )

        assert message.startswith("error: refused")
        assert "return a + b" in backend.read("/calc.py").file_data["content"]


def _tool(backend, name):
    return next(tool for tool in build_sandbox_tools(backend) if tool.name == name)


class TestSpecialists:
    def test_the_security_reviewer_has_no_shell(self):
        assert "run_command" not in SECURITY.tool_names()
        assert "grep" in SECURITY.tool_names()

    def test_the_correctness_reviewer_can_run_and_probe(self):
        assert {"run_command", "write_probe_test"} <= set(CORRECTNESS.tool_names())

    def test_the_documentation_reviewer_can_run_but_not_write(self):
        assert "run_command" in DOCUMENTATION.tool_names()
        assert "write_probe_test" not in DOCUMENTATION.tool_names()

    @pytest.mark.parametrize(
        ("criterion", "expected"),
        [
            ("Correctness: the code behaves as specified", "correctness"),
            ("Security: input validation and secrets handling", "security"),
            ("Documentation: the README explains the design", "documentation"),
        ],
    )
    def test_a_criterion_selects_the_reviewer_that_matches_it(self, criterion, expected):
        assert [s.name for s in select_specialists(criterion)] == [expected]

    def test_a_criterion_that_matches_nothing_still_gets_investigated(self):
        assert select_specialists("Aesthetics of the colour palette") == [CORRECTNESS]

    def test_an_explicit_request_wins_over_the_wording(self):
        chosen = select_specialists("Correctness of the algorithm", ["security"])

        assert [s.name for s in chosen] == ["security"]

    def test_an_unknown_request_falls_back_to_the_wording(self):
        chosen = select_specialists("Security of the endpoint", ["nonexistent"])

        assert [s.name for s in chosen] == ["security"]

    def test_each_subagent_is_bound_to_this_sandbox_and_its_own_tools(self, backend):
        agents = {agent["name"]: agent for agent in build_subagents(backend, list(SPECIALISTS))}

        assert set(agents) == {"correctness", "security", "documentation"}
        assert {tool.name for tool in agents["security"]["tools"]} == {
            "list_assets",
            "inspect_asset",
            "read_evidence",
            "read_criterion",
        }
        assert {tool.name for tool in agents["correctness"]["tools"]} == {
            "list_assets",
            "inspect_asset",
            "read_evidence",
            "read_criterion",
            "run_command",
            "run_tests",
            "write_probe_test",
        }
        assert "run_command" not in {
            tool.name for tool in agents["security"]["tools"]
        }, "the reviewer that reads source has no shell, and must not acquire one"
        middleware = agents["security"]["middleware"][0]
        assert middleware.backend is backend


class TestCheckpointing:
    def test_memory_is_the_default_and_really_saves(self):
        saver = build_checkpointer()

        assert type(saver).__name__ == "InMemorySaver"

    def test_checkpointing_can_be_turned_off(self):
        assert build_checkpointer("none") is None

    def test_an_unknown_saver_is_refused(self):
        with pytest.raises(ConfigurationError, match="unknown agent checkpointer"):
            build_checkpointer("redis")

    def test_postgres_without_a_dsn_says_what_is_missing(self):
        with pytest.raises(ConfigurationError, match="AGENT_CHECKPOINT_DSN"):
            build_checkpointer("postgres")

    def test_postgres_without_the_package_names_the_package(self, settings, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "langgraph.checkpoint.postgres", None)
        settings.GRADELLM = {
            **settings.GRADELLM,
            "AGENT_CHECKPOINT_DSN": "postgresql://localhost/gradellm",
        }

        with pytest.raises(ConfigurationError, match="langgraph-checkpoint-postgres"):
            build_checkpointer("postgres")

    def test_status_reports_durability_without_raising(self, settings, monkeypatch):
        import sys

        monkeypatch.setitem(sys.modules, "langgraph.checkpoint.postgres", None)
        settings.GRADELLM = {
            **settings.GRADELLM,
            "AGENT_CHECKPOINT_DSN": "postgresql://localhost/gradellm",
        }

        memory = checkpointer_status("memory")
        postgres = checkpointer_status("postgres")

        assert memory == {
            "kind": "memory",
            "durable": False,
            "available": True,
            "saver": "InMemorySaver",
        }
        assert postgres["available"] is False
        assert "langgraph-checkpoint-postgres" in postgres["reason"]


class TestRegistration:
    def test_register_all_puts_the_judges_and_worker_in_the_registries(self):
        from gradellm.judges.base import judge_registry
        from gradellm.workers.base import worker_registry

        registered = register_all()

        for name in registered["judges"]:
            assert name in judge_registry
        for name in registered["workers"]:
            assert name in worker_registry

    def test_register_all_is_idempotent(self):
        assert register_all() == register_all()

    def test_the_judge_reports_itself_unusable_without_a_credential(self, monkeypatch):
        from gradellm.judges.base import judge_registry

        register_all()
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
        judge = judge_registry.get("langgraph-free")

        assert judge.is_available() is False
        assert "OPENROUTER_API_KEY" in judge.unavailable_reason()

    def test_an_unusable_agent_judge_is_dropped_from_a_panel_with_no_fallback(
        self, monkeypatch
    ):
        from gradellm.judges.base import resolve_judges

        register_all()
        monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

        selection = resolve_judges(["langgraph-free"], fallback=None)

        assert selection.selected == []
        assert selection.unavailable == ["langgraph-free"]

    def test_the_judge_becomes_available_once_a_credential_exists(self, monkeypatch):
        from gradellm.judges.base import judge_registry

        register_all()
        monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")

        assert judge_registry.get("langgraph-free").is_available() is True

    def test_the_worker_is_off_unless_a_criterion_asks_for_it(self):
        from gradellm.agents.worker import LangGraphAgentWorker
        from gradellm.workers.base import CriterionView, WorkerContext

        worker = LangGraphAgentWorker()
        plain = CriterionView(
            key="correctness",
            title="Correctness",
            description="",
            weight=40,
            judge_prompt="",
            score_anchors=[],
            is_critical=False,
            checks=[],
        )
        opted_in = CriterionView(
            key="correctness",
            title="Correctness",
            description="",
            weight=40,
            judge_prompt="",
            score_anchors=[],
            is_critical=False,
            checks=[{"type": "judge", "config": {"langgraph": True}}],
        )
        context = WorkerContext(run_id="r", tenant_slug="t", assets=[], criteria=[])

        context.criterion = plain
        assert worker._is_enabled(context) is False

        context.criterion = opted_in
        assert worker._is_enabled(context) is True


@pytest.fixture
def agent_judge_named():
    from gradellm.agents.judge import LangGraphJudge
    from gradellm.judges.base import judge_registry

    judge = LangGraphJudge(
        llm=ScriptedChatModel(plan=SCRIPTED_PLAN, delegate_to=["correctness"])
    )
    judge.name = "langgraph-scripted"
    judge_registry.register(judge.name, judge, version=judge.version)
    yield judge.name
    judge_registry.unregister(judge.name)


SCRIPTED_PLAN = {
    "questions": ["Does the suite pass?"],
    "specialists": ["correctness"],
}


@pytest.mark.django_db
def test_the_orchestrator_can_run_the_agent_worker_end_to_end(
    tenant, rubric, assignment, learner, settings, agent_judge_named
):
    from gradellm.core.enums import EvidenceKind, RunStatus
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence
    from gradellm.rubrics.models import Check
    from gradellm.submissions.services import IncomingFile, ingest_submission

    register_all()
    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "local",
        "LANGGRAPH_JUDGES": [agent_judge_named],
    }

    criterion = rubric.criteria.get(key="correctness")
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="agentic",
        check_type=Check.CheckType.JUDGE,
        config={"langgraph": True},
    )
    rubric.refresh_fingerprint()

    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path=path, data=data) for path, data in SUBMISSION_FILES.items()],
    )

    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    assert run.status in (RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)

    produced = Evidence.objects.filter(run=run, producer="agent.langgraph")
    keys = {row.key for row in produced}
    assert "judge.correctness" in keys
    assert "agent.transcript.correctness" in keys
    assert "agent.graph.correctness" in keys

    judgment = produced.get(key="judge.correctness", kind=EvidenceKind.JUDGMENT)
    assert judgment.value["score"] == DEFAULT_VERDICT["score"]
    assert judgment.weight == 1.5

    transcript = produced.get(key="agent.transcript.correctness").artifacts["transcript"]
    assert any(
        entry["tool"] == "run_command" for entry in transcript
    ), "the agent should have executed the submission inside the sandbox"

    graph = produced.get(key="agent.graph.correctness").artifacts
    assert "verdict" in graph["nodes"] and "critique" in graph["nodes"]
    assert graph["checkpointer"]["kind"] == "memory"


@pytest.mark.django_db
def test_the_agent_worker_stays_out_of_the_way_when_no_criterion_asks_for_it(
    submission, rubric, settings
):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.evidence.models import Evidence

    register_all()

    run = run_evaluation(create_run(submission=submission, rubric=rubric))

    assert not Evidence.objects.filter(run=run, producer="agent.langgraph").exists()
    assert run.grade is not None
