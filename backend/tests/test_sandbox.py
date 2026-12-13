from __future__ import annotations

import pytest

from gradellm.core.exceptions import SandboxError
from gradellm.sandbox.base import SandboxLimits, is_command_allowed
from gradellm.sandbox.providers import LocalSandbox

pytestmark = pytest.mark.django_db


@pytest.fixture
def sandbox():
    return LocalSandbox()


@pytest.fixture
def limits():
    return SandboxLimits(timeout_s=15, memory_mb=512, max_commands=10)


class TestExecution:
    def test_runs_a_command_and_captures_output(self, sandbox, limits):
        with sandbox.create(files={"a.txt": b"hello"}, limits=limits) as session:
            result = session.exec("cat a.txt")
            assert result.ok
            assert result.stdout.strip() == "hello"
            assert result.exit_code == 0

    def test_reports_a_non_zero_exit(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            result = session.exec("exit 3")
            assert not result.ok
            assert result.exit_code == 3

    def test_state_persists_between_commands(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            session.exec("echo persisted > note.txt")
            assert session.exec("cat note.txt").stdout.strip() == "persisted"

    def test_timeout_is_enforced(self, sandbox):
        with sandbox.create(files={}, limits=SandboxLimits(timeout_s=1)) as session:
            result = session.exec("sleep 5")
            assert result.timed_out
            assert result.exit_code == 124

    def test_command_budget_is_enforced(self, sandbox):
        with sandbox.create(files={}, limits=SandboxLimits(max_commands=3)) as session:
            for _ in range(3):
                assert session.exec("true").exit_code == 0
            blocked = session.exec("true")
            assert blocked.exit_code == 124
            assert "Command limit" in blocked.stderr

    def test_output_is_truncated_rather_than_unbounded(self, sandbox):
        limits = SandboxLimits(timeout_s=20, max_output_bytes=2000)
        with sandbox.create(files={}, limits=limits) as session:
            result = session.exec("for i in $(seq 1 5000); do echo line$i; done")
            assert result.truncated
            assert len(result.stdout) < 4000
            assert "omitted" in result.stdout

    def test_secrets_do_not_leak_into_the_sandbox(self, sandbox, limits, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-be-visible")
        with sandbox.create(files={}, limits=limits) as session:
            result = session.exec("env")
            assert "sk-should-not-be-visible" not in result.stdout
            assert "ANTHROPIC_API_KEY" not in result.stdout

    def test_workdir_is_removed_on_close(self, sandbox, limits):
        import os

        session = sandbox.create(files={"x.txt": b"x"}, limits=limits)
        workdir = session.workdir
        assert os.path.isdir(workdir)
        session.close()
        assert not os.path.exists(workdir)


class TestFileOperations:
    def test_read_and_list(self, sandbox, limits):
        files = {"main.py": b"print(1)", "docs/readme.md": b"# hi"}
        with sandbox.create(files=files, limits=limits) as session:
            assert session.read_file("main.py") == "print(1)"
            entries = session.list_dir(".")
            assert "main.py" in entries
            assert "docs/" in entries

    def test_write_creates_parent_directories(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            session.write_file("gradellm_probe/test_x.py", "assert True")
            assert session.read_file("gradellm_probe/test_x.py") == "assert True"

    def test_path_traversal_is_refused(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            with pytest.raises(SandboxError, match="escapes the sandbox"):
                session.read_file("../../etc/passwd")
            with pytest.raises(SandboxError, match="escapes the sandbox"):
                session.write_file("../escape.txt", "nope")

    def test_missing_file_raises(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            with pytest.raises(SandboxError, match="no such file"):
                session.read_file("nope.txt")


class TestCommandFiltering:
    @pytest.mark.parametrize("command", ["rm -rf /", "mkfs.ext4 /dev/sda", "shutdown now"])
    def test_destructive_commands_are_blocked(self, command):
        allowed, reason = is_command_allowed(command, SandboxLimits())
        assert not allowed
        assert "blocked pattern" in reason

    def test_network_tools_are_blocked_when_network_is_off(self):
        allowed, reason = is_command_allowed("curl https://example.com", SandboxLimits())
        assert not allowed
        assert "network access is disabled" in reason

    def test_network_tools_are_allowed_when_network_is_on(self):
        allowed, _ = is_command_allowed("curl https://example.com", SandboxLimits(network=True))
        assert allowed

    def test_ordinary_commands_pass(self):
        assert is_command_allowed("python -m pytest -q", SandboxLimits())[0]

    def test_blocked_command_is_refused_at_execution_too(self, sandbox, limits):
        with sandbox.create(files={}, limits=limits) as session:
            result = session.exec("curl https://example.com")
            assert result.exit_code == 126
            assert "network access is disabled" in result.stderr


class TestTestWorker:
    def _submission_with_tests(self, tenant, assignment, passing: bool):
        from gradellm.submissions.services import IncomingFile, ingest_submission

        expected = 3 if passing else 99
        suite = (
            "import unittest\n\n"
            "from calc import add\n\n\n"
            "class TestAdd(unittest.TestCase):\n"
            "    def test_add(self):\n"
            f"        self.assertEqual(add(1, 2), {expected})\n\n\n"
            'if __name__ == "__main__":\n'
            "    unittest.main()\n"
        )
        return ingest_submission(
            tenant=tenant,
            assignment=assignment,
            files=[
                IncomingFile(path="calc.py", data=b"def add(a, b):\n    return a + b\n"),
                IncomingFile(path="test_calc.py", data=suite.encode()),
            ],
        )

    @pytest.fixture(autouse=True)
    def _enable_local_sandbox(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "local"}

    def test_passing_suite_produces_execution_evidence(self, tenant, assignment, rubric):
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.evidence.models import Evidence

        submission = self._submission_with_tests(tenant, assignment, passing=True)
        run = run_evaluation(create_run(submission=submission, rubric=rubric))

        ratio = Evidence.objects.filter(run=run, key="tests.pass_ratio").first()
        assert ratio is not None, "the test worker produced no pass-ratio metric"
        assert ratio.normalized_value == pytest.approx(1.0)
        assert ratio.modality == "execution"
        assert ratio.weight > 1.0
        assert ratio.confidence == 1.0
        assert Evidence.objects.filter(run=run, key="tests.all_passed").exists()

    def test_failing_suite_is_recorded_as_a_violation(self, tenant, assignment, rubric):
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.evidence.models import Evidence

        submission = self._submission_with_tests(tenant, assignment, passing=False)
        run = run_evaluation(create_run(submission=submission, rubric=rubric))

        failure = Evidence.objects.filter(run=run, key="tests.failures").first()
        assert failure is not None
        assert failure.severity in ("high", "medium")
        assert failure.modality == "execution"

        ratio = Evidence.objects.filter(run=run, key="tests.pass_ratio").first()
        assert ratio.normalized_value == pytest.approx(0.0)

    @pytest.mark.parametrize(
        ("suite", "expected_ratio"),
        [
            ("def test_first(): assert True\ndef test_second(): assert False\n", 0.5),
            (
                "import unittest\n@unittest.skip('fixture unavailable')\ndef test_first(): pass\n",
                None,
            ),
        ],
    )
    def test_execution_criterion_uses_only_executed_tests(
        self, tenant, assignment, rubric, suite, expected_ratio
    ):
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.scoring.models import CriterionScore
        from gradellm.submissions.services import IncomingFile, ingest_submission

        criterion = rubric.criteria.get(key="correctness")
        criterion.modality_weights = {"execution": 1}
        criterion.save(update_fields=["modality_weights"])
        criterion.checks.create(
            tenant=tenant, key="suite", check_type="worker", config={"worker": "sandbox.tests"}
        )
        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            files=[IncomingFile(path="test_delivery.py", data=suite.encode())],
        )
        run = run_evaluation(
            create_run(
                submission=submission, rubric=rubric, options={"workers": ["sandbox.tests"]}
            )
        )
        score = CriterionScore.objects.get(run=run, criterion=criterion)
        if expected_ratio is None:
            assert score.needs_review and "no scorable execution" in score.review_reason
            assert run.evidence.filter(key="tests.no_results").exists()
        else:
            assert score.ratio == expected_ratio
            assert score.points == criterion.weight * expected_ratio

    def test_absent_sandbox_is_reported_not_failed(self, tenant, assignment, rubric, settings):
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.evidence.models import Evidence
        from gradellm.scoring.models import Grade

        settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "none"}
        submission = self._submission_with_tests(tenant, assignment, passing=True)
        run = run_evaluation(create_run(submission=submission, rubric=rubric))

        note = Evidence.objects.filter(run=run, key="tests.unavailable").first()
        assert note is not None
        assert note.kind == "observation"
        assert Grade.objects.filter(run=run).exists()


class TestAgenticJudgeWiring:
    def test_sandbox_request_includes_matching_excerpts_and_cache_salt(
        self, submission, rubric, settings, mocker
    ):
        from gradellm.core.exceptions import JudgeError
        from gradellm.evaluation.orchestrator import run_evaluation
        from gradellm.evaluation.services import create_run
        from gradellm.judges.base import judge_registry

        settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "local"}
        criterion = rubric.criteria.get(key="correctness")
        criterion.checks.create(
            tenant=rubric.tenant, key="behaviour", check_type="judge", config={"agentic": True}
        )
        judge = judge_registry.get("claude-agentic")
        mocker.patch.object(judge, "is_available", return_value=True)
        call = mocker.patch.object(
            judge, "judge_with_sandbox", side_effect=JudgeError("Provider unavailable")
        )
        run = run_evaluation(
            create_run(
                submission=submission,
                rubric=rubric,
                options={
                    "workers": ["judge.agentic"],
                    "agentic_judges": [judge.name],
                    "cache_salt": "fresh-request",
                },
            )
        )

        call.assert_called_once()
        request = call.call_args.args[0]
        assert request.cache_salt == "fresh-request"
        assert [item["path"] for item in request.excerpts] == ["src/inventory.py"]
        assert "class Inventory" in request.excerpts[0]["content"]
        assert run.evidence.filter(key="judge.agentic_failed").exists()
        assert not run.evidence.judgments().exists()

    def test_agentic_judges_are_registered(self):
        from gradellm.judges.base import judge_registry

        assert "claude-agentic" in judge_registry
        assert "claude-agentic-fast" in judge_registry

    def test_agentic_worker_is_off_unless_a_criterion_opts_in(
        self, tenant, assignment, rubric, submission, settings
    ):
        from gradellm.evaluation.orchestrator import Orchestrator
        from gradellm.evaluation.services import create_run
        from gradellm.workers.base import worker_registry

        settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "local"}
        run = create_run(submission=submission, rubric=rubric)
        worker = worker_registry.get("judge.agentic")

        criterion = rubric.criteria.first()
        plan = Orchestrator(run).plan()
        steps = [s for s in plan.steps if s.worker_name == "judge.agentic"]
        assert steps, "the agentic worker should be planned, then skip at run time"

        from gradellm.evaluation.orchestrator import criterion_view
        from gradellm.workers.base import WorkerContext

        ctx = WorkerContext(
            run_id=str(run.id),
            tenant_slug=tenant.slug,
            assets=[],
            criteria=[],
            criterion=criterion_view(criterion),
        )
        assert worker._is_enabled(ctx) is False

        ctx.config = {"agentic": True}
        assert worker._is_enabled(ctx) is True

    def test_criterion_check_can_request_agentic_judging(self, tenant, rubric):
        from gradellm.evaluation.orchestrator import criterion_view
        from gradellm.rubrics.models import Check
        from gradellm.workers.base import WorkerContext, worker_registry

        criterion = rubric.criteria.get(key="correctness")
        Check.objects.create(
            tenant=tenant,
            criterion=criterion,
            key="behaviour",
            check_type=Check.CheckType.JUDGE,
            config={"agentic": True},
        )
        ctx = WorkerContext(
            run_id="x",
            tenant_slug=tenant.slug,
            assets=[],
            criteria=[],
            criterion=criterion_view(criterion),
        )
        assert worker_registry.get("judge.agentic")._is_enabled(ctx) is True

    def test_agentic_judge_falls_back_to_reading_without_a_sandbox(self, monkeypatch):
        from gradellm.judges.base import JudgeRequest, JudgeVerdict
        from gradellm.judges.providers.agentic import AgenticJudge

        def fake_judge(self, request):
            return JudgeVerdict(
                score=8.0, max_score=10.0, reasoning="Looks fine.", confidence=0.9
            )

        monkeypatch.setattr(
            "gradellm.judges.providers.anthropic_judge.AnthropicJudge.judge", fake_judge
        )
        verdict = AgenticJudge().judge(
            JudgeRequest(
                criterion_key="correctness",
                criterion_title="Correctness",
                criterion_description="",
                max_score=10.0,
            )
        )
        assert verdict.score == 8.0
        assert "No sandbox was available" in verdict.reasoning
        assert verdict.confidence <= 0.6


@pytest.mark.parametrize(
    ("output", "counts"),
    [
        ("1 failed, 2 passed in 0.4s", (2, 1, 0)),
        ("== 1 passed, 2 errors, 1 skipped in 0.4s ==", (1, 2, 1)),
        ("no tests ran in 0.02s", (0, 0, 0)),
        (
            "Ran 4 tests in 0.001s\n\nFAILED (errors=1, skipped=1, unexpected successes=1)",
            (1, 2, 1),
        ),
        ("Ran 1 test in 0.001s\n\nOK (skipped=1)", (0, 0, 1)),
        ("Tests: 1 failed, 1 skipped, 3 passed, 5 total", (3, 1, 1)),
        (
            "test result: ok. 1 passed; 0 failed; 1 ignored\ntest result: FAILED. 1 passed; 1 failed; 0 ignored",
            (2, 1, 1),
        ),
        ("No runner available", None),
    ],
)
def test_runner_summaries_count_failures_and_skips(output, counts):
    from gradellm.workers.sandbox import _parse_counts

    assert _parse_counts(output) == counts


def test_closed_session_blocks_file_operations():
    session = LocalSandbox().create(files={"a.txt": b"hi"}, limits=SandboxLimits())
    session.close()
    with pytest.raises(RuntimeError):
        session.read_file("a.txt")
    with pytest.raises(RuntimeError):
        session.write_file("b.txt", "x")
    with pytest.raises(RuntimeError):
        session.list_dir(".")


def test_probe_backend_rejects_symlink_escape(tmp_path):
    import os

    from gradellm.agents.backend import SandboxSessionBackend

    session = LocalSandbox().create(files={"a.txt": b"hi"}, limits=SandboxLimits())
    try:
        probe_dir = os.path.join(session.workdir, "gradellm_probe")
        os.makedirs(probe_dir, exist_ok=True)
        outside = tmp_path / "secret.txt"
        outside.write_text("top-secret", encoding="utf-8")
        link = os.path.join(probe_dir, "escape.txt")
        try:
            os.symlink(str(outside), link)
        except OSError:
            pytest.skip("symlinks require elevated privileges on this host")

        backend = SandboxSessionBackend(session)
        refusal = backend._refuse_outside_probe("gradellm_probe/escape.txt", "read")
        assert "symlink" in refusal
    finally:
        session.close()


def test_forged_zip_header_size_is_caught_during_streaming(settings):
    import io
    import zipfile

    from gradellm.submissions.services import IncomingFile, expand_archives

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", b"A" * 4096)

    settings.GRADELLM = {**settings.GRADELLM, "MAX_ASSET_BYTES": 1024}
    expanded = expand_archives([IncomingFile(path="bundle.zip", data=buf.getvalue())])
    assert [f.path for f in expanded] == ["bundle.zip"]


@pytest.mark.skipif(__import__("os").name != "posix", reason="POSIX process groups only")
def test_local_sandbox_timeout_kills_backgrounded_children():
    import os
    import time

    marker = f"/tmp/gradellm-orphan-{os.getpid()}.txt"
    if os.path.exists(marker):
        os.remove(marker)
    session = LocalSandbox().create(files={}, limits=SandboxLimits(timeout_s=1))
    try:
        res = session.exec(f"(sleep 2; touch {marker}) & wait", timeout_s=1)
        assert res.timed_out is True
        time.sleep(2.2)
        assert not os.path.exists(marker)
    finally:
        if os.path.exists(marker):
            os.remove(marker)
        session.close()


def test_sandbox_not_started_for_submission_without_runner(submission, monkeypatch):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.sandbox import providers

    def unexpected(assets):
        raise AssertionError("No executable tests were supplied")

    monkeypatch.setattr(providers, "session_for_assets", unexpected)
    run = run_evaluation(
        create_run(submission=submission, options={"workers": ["sandbox.tests"]})
    )
    assert run.evidence.filter(key="tests.no_runner").exists()
    assert run.steps.get(worker="sandbox.tests").output == {"ran": False}


def test_runner_uses_worker_provider_within_its_limits(settings, monkeypatch):
    from gradellm.sandbox import providers
    from gradellm.workers.base import WorkerContext

    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "docker",
        "SANDBOX_CPU_LIMIT": "1",
        "SANDBOX_MEMORY_LIMIT": "1g",
    }
    monkeypatch.setattr(providers, "session_for_assets", lambda assets, **kwargs: kwargs)
    ctx = WorkerContext(
        run_id="r",
        tenant_slug="demo",
        assets=[],
        criteria=[],
        sandbox={"cpus": 12, "memory_mb": 128, "network": True, "max_commands": 4},
    )
    result = providers.session_for_worker(ctx)
    assert result["provider"] == "docker"
    limits = result["limits"]
    assert limits.cpus == 1 and limits.memory_mb == 128 and not limits.network
    assert limits.max_commands == 4
    ctx.sandbox["provider"] = "local"
    assert providers.session_for_worker(ctx) is None


def test_visual_tools_only_available_in_offline_docker(settings):
    from types import SimpleNamespace

    from gradellm.sandbox.base import ExecResult, SandboxLimits, SandboxSession
    from gradellm.sandbox.visual import visual_tools
    from gradellm.tools.actions import ToolContext

    calls = []

    def execute(session, command, timeout_s):
        calls.append(command)
        return ExecResult(command=command, stdout="Browser checked", exit_code=0)

    session = SandboxSession(
        "test",
        "docker",
        "",
        SandboxLimits(),
        _backend=SimpleNamespace(is_isolated=True, exec=execute),
    )
    backend = SimpleNamespace(session=session, record=lambda name, payload, result, ok: result)
    assert not visual_tools(backend, ToolContext())
    settings.GRADELLM = {**settings.GRADELLM, "VISUAL_SANDBOX": True}
    session.limits.network = True
    assert not visual_tools(backend, ToolContext())
    session.limits.network = False
    session.provider = "local"
    assert not visual_tools(backend, ToolContext())
    session.provider = "docker"
    tools = {t.name: t for t in visual_tools(backend, ToolContext())}
    browser = tools["test_browser"]
    browser.invoke({"path": "../page.html"})
    browser.invoke({"steps": [{"action": "eval", "selector": "body"}]})
    browser.invoke({"width": 1})
    assert not calls
    assert (
        browser.invoke(
            {
                "path": "form.html",
                "width": 375,
                "steps": [{"action": "click", "selector": "#submit"}],
            }
        )
        == "Browser checked"
    )
    assert len(calls) == 1 and "#submit" not in calls[0]
