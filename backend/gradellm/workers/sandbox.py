from __future__ import annotations

import re
import time

import structlog

from gradellm.core.enums import Modality, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.agent_inputs import (
    agent_excerpts,
    agent_review_enabled,
    available_agents,
    configured_agents,
)
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker

logger = structlog.get_logger(__name__)

TEST_RUNNERS: list[tuple[str, str, str]] = [
    ("pytest.ini", "python", "python -m pytest -v --no-header"),
    ("pyproject.toml", "python", "python -m pytest -v --no-header"),
    ("setup.cfg", "python", "python -m pytest -v --no-header"),
    ("requirements.txt", "python", "python -m pytest -v --no-header"),
    ("package.json", "node", "npm test --silent"),
    ("Cargo.toml", "rust", "cargo test --quiet"),
    ("go.mod", "go", "go test ./..."),
    ("pom.xml", "java", "mvn -q -B test"),
    ("build.gradle", "java", "gradle test --quiet"),
    ("Gemfile", "ruby", "bundle exec rspec"),
]

_UNITTEST_SUMMARY = re.compile(
    r"^Ran (\d+) tests? in [\d.]+s\s*^(?:OK|FAILED)(?: \(([^)]+)\))?[ \t]*$", re.M
)
_CARGO_SUMMARY = re.compile(
    r"^test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored", re.M
)
_PYTEST_SUMMARY = re.compile(
    r"(?:\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?)"
    r"(?:, | in ))+[\d.]+s(?: \(.*?\))?"
)


@register_worker
class SandboxTestWorker(BaseWorker):
    name = "sandbox.tests"
    version = "0.3.2"
    scope = "submission"
    pool = "runner"
    produces = (
        "tests.ran",
        "tests.pass_ratio",
        "tests.passed",
        "tests.failed",
        "tests.duration_ms",
    )
    estimated_duration_s = 60

    def cache_fields(self, ctx: WorkerContext) -> dict:
        from gradellm.sandbox.providers import sandbox_cache_identity

        return {**super().cache_fields(ctx), "sandbox": sandbox_cache_identity()}

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.sandbox.providers import session_for_worker

        filenames = {view.path.rsplit("/", 1)[-1] for view in ctx.assets}
        command = ctx.option("test_command")
        ecosystem = "custom"
        if not command:
            for marker, name, candidate in TEST_RUNNERS:
                if marker in filenames:
                    command, ecosystem = candidate, name
                    break

        if not command:
            test_files = [
                asset
                for asset in ctx.assets
                if re.search(r"(^|/)(test_[^/]+|[^/]+_test)\.py$", asset.path)
            ]
            if test_files:
                stdlib_suite = all(
                    "/" not in asset.path
                    and asset.path.startswith("test_")
                    and re.search(r"\b(?:import|from) unittest\b", asset.text)
                    and not re.search(r"^(?:async )?def test_", asset.text, re.M)
                    for asset in test_files
                )
                command = (
                    "python -m unittest discover -v"
                    if stdlib_suite
                    else "python -m pytest -v --no-header"
                )
                ecosystem = "python"

        if not command:
            evidence.observation(
                "tests.no_runner",
                {"filenames": sorted(filenames)[:40]},
                summary="No recognised test configuration was found in the submission.",
            )
            return WorkerResult(output={"ran": False})

        session = session_for_worker(ctx)
        if session is None:
            evidence.observation(
                "tests.unavailable",
                {"reason": "no sandbox provider is configured or available"},
                summary=(
                    "No sandbox is available, so the submission was not executed. "
                    "Runtime behaviour could not be assessed."
                ),
            )
            return WorkerResult(output={"available": False}, cacheable=False)

        try:
            with session:
                if not session._backend.is_isolated:
                    evidence.observation(
                        "sandbox.not_isolated",
                        {"provider": session.provider},
                        summary=(
                            f"Executed via the '{session.provider}' provider, which "
                            "does not isolate untrusted code."
                        ),
                    )
                return self._run_tests(ctx, evidence, session, command, ecosystem)
        except Exception as exc:
            evidence.error("tests.sandbox_failed", f"The sandbox failed: {exc}")
            return WorkerResult(output={"available": False, "error": str(exc)}, cacheable=False)

    def _run_tests(self, ctx, evidence, session, command, ecosystem) -> WorkerResult:
        install = ctx.option("install_command")
        if install:
            install_result = session.exec(install, timeout_s=300)
            if not install_result.ok:
                evidence.observation(
                    "tests.install_failed",
                    {"exit_code": install_result.exit_code},
                    summary=f"Dependency installation failed: {install_result.stderr[:300]}",
                )

        result = session.exec(command)
        output = f"{result.stdout}\n{result.stderr}"

        evidence.metric(
            "tests.duration_ms",
            result.duration_ms,
            summary=f"Test run took {result.duration_ms / 1000:.1f}s",
            modality=Modality.EXECUTION,
        )
        evidence.artifact(
            "tests.output",
            summary=f"Output of `{command}`",
            artifacts={
                "command": command,
                "exit_code": result.exit_code,
                "stdout": result.stdout[:20_000],
                "stderr": result.stderr[:20_000],
            },
        )

        if result.timed_out:
            evidence.violation(
                "tests.timeout",
                f"The test suite did not finish within {session.limits.timeout_s}s.",
                severity=Severity.HIGH,
                modality=Modality.EXECUTION,
            )
            return WorkerResult(output={"available": True, "ran": True, "timed_out": True})

        counts = _parse_counts(output)
        if counts is None:
            if result.ok:
                evidence.satisfaction(
                    "tests.ran",
                    f"`{command}` completed successfully.",
                    modality=Modality.EXECUTION,
                )
            else:
                evidence.violation(
                    "tests.ran",
                    f"`{command}` exited with code {result.exit_code}.",
                    severity=Severity.HIGH,
                    modality=Modality.EXECUTION,
                    locator={"command": command},
                )
            return WorkerResult(
                output={"available": True, "ran": True, "exit_code": result.exit_code}
            )

        passed, failed, skipped = counts
        total = passed + failed
        if skipped:
            evidence.metric(
                "tests.skipped",
                skipped,
                summary=f"{skipped} test(s) skipped",
                modality=Modality.EXECUTION,
            )
        if not total or (not result.ok and not failed):
            if not result.ok and (total or result.exit_code != 5):
                evidence.violation(
                    "tests.ran",
                    f"The test command exited with code {result.exit_code} without a complete result.",
                    modality=Modality.EXECUTION,
                )
            else:
                evidence.observation(
                    "tests.no_results",
                    {"skipped": skipped},
                    summary="No passing or failing test results were available.",
                    modality=Modality.EXECUTION,
                )
            return WorkerResult(
                output={
                    "available": True,
                    "ran": True,
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                    "exit_code": result.exit_code,
                }
            )
        ratio = passed / total

        evidence.metric(
            "tests.passed",
            passed,
            summary=f"{passed} test(s) passed",
            modality=Modality.EXECUTION,
        )
        evidence.metric(
            "tests.failed",
            failed,
            summary=f"{failed} test(s) failed",
            modality=Modality.EXECUTION,
        )
        evidence.metric(
            "tests.pass_ratio",
            round(ratio, 4),
            normalized=ratio,
            summary=f"{passed}/{total} tests passed ({ratio:.0%})",
            modality=Modality.EXECUTION,
            weight=2.0,
            confidence=1.0,
        )

        if failed:
            evidence.violation(
                "tests.failures",
                f"{failed} of {total} tests failed.",
                severity=Severity.HIGH if ratio < 0.8 else Severity.MEDIUM,
                modality=Modality.EXECUTION,
                confidence=1.0,
                locator={"command": command, "failures": _failing_names(output)[:20]},
            )
        else:
            evidence.satisfaction(
                "tests.all_passed",
                f"All {total} executed tests passed.",
                modality=Modality.EXECUTION,
                weight=2.0,
            )

        return WorkerResult(
            output={
                "available": True,
                "ran": True,
                "ecosystem": ecosystem,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "pass_ratio": round(ratio, 4),
            }
        )


@register_worker
class AgenticJudgeWorker(BaseWorker):
    name = "judge.agentic"
    version = "0.3.0"
    scope = "criterion"
    pool = "agent"
    depends_on = ("sandbox.tests", "tests.defined", "code.metrics", "structure.inspect")
    produces = ("judge.*", "agent.transcript")
    estimated_duration_s = 180
    costs_money = True

    def matches(self, asset) -> bool:  # pragma: no cover
        return True

    def cache_fields(self, ctx: WorkerContext) -> dict:
        from gradellm.judges.base import judge_available
        from gradellm.sandbox.providers import sandbox_cache_identity
        from gradellm.testing.selection import suite_cache_identity

        fields = super().cache_fields(ctx)
        if self._is_enabled(ctx):
            fields["suites"] = suite_cache_identity(ctx.run_id)
        fields["requested"] = self._judge_names(ctx)
        fields["judges"] = [
            (
                judge.name,
                judge.version,
                getattr(judge, "model_spec", judge.model),
                judge_available(judge),
            )
            for judge in configured_agents(fields["requested"])
        ]
        fields["sandbox"] = sandbox_cache_identity()
        fields["mode"] = ctx.judge_mode
        return fields

    def _judge_names(self, ctx: WorkerContext) -> list[str]:
        from django.conf import settings

        defaults = settings.GRADELLM.get("AGENTIC_JUDGES") or ["claude-agentic"]
        requested = ctx.option("agentic_judges", ctx.option("judges", defaults))
        return list(dict.fromkeys(requested or []))

    def _is_enabled(self, ctx: WorkerContext) -> bool:
        return agent_review_enabled(self.name, ctx)

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.judges.base import JudgeRequest
        from gradellm.judges.providers.agentic import AGENTIC_LIMITS
        from gradellm.sandbox.providers import session_for_worker

        criterion = ctx.criterion
        if criterion is None or not self._is_enabled(ctx):
            return WorkerResult(output={"skipped": True})

        requested = self._judge_names(ctx)
        available = available_agents(requested, evidence, "judge.agentic_unavailable")
        if not available:
            return WorkerResult(output={"available": False}, cacheable=False)

        session = session_for_worker(ctx, limits=AGENTIC_LIMITS)
        if session is None:
            evidence.error(
                "judge.agentic_no_sandbox",
                "The requested agent review requires a sandbox. No review was run.",
            )
            return WorkerResult(output={"available": False}, cacheable=False)

        request = JudgeRequest(
            criterion_key=criterion.key,
            criterion_title=criterion.title,
            criterion_description=criterion.description,
            max_score=criterion.weight,
            guidance=criterion.judge_prompt,
            anchors=criterion.score_anchors,
            mode=ctx.judge_mode,
            instructions=ctx.instructions,
            excerpts=agent_excerpts(ctx),
            facts=self._facts(ctx),
            seed=ctx.seed,
            tenant_slug=ctx.tenant_slug,
            run_id=ctx.run_id,
            cache_salt=ctx.cache_salt,
        )

        total_cost = 0.0
        total_tokens = 0
        scores: list[float] = []

        from gradellm.spend.meter import SpendMeter
        from gradellm.spend.models import CallOutcome

        meter = SpendMeter.for_run_id(ctx.run_id)

        from gradellm.tools.actions import ToolContext

        tool_context = ToolContext.from_worker(ctx, session=session)

        try:
            with session:
                for judge in available:
                    decision = meter.guard(judge.name)
                    if not decision.allowed:
                        evidence.error(
                            "judge.refused",
                            f"{judge.name} was not run: {decision.reason}",
                            detail={"judge": judge.name, "detail": decision.reason},
                        )
                        continue

                    started = time.perf_counter()
                    try:
                        verdict, transcript = judge.judge_with_sandbox(
                            request, session, tool_context
                        )
                    except Exception as exc:
                        meter.record_failure(
                            judge.name,
                            latency_s=time.perf_counter() - started,
                            outcome=CallOutcome.ERROR,
                        )
                        evidence.error("judge.agentic_failed", f"{judge.name}: {exc}")
                        continue

                    meter.record(
                        judge.name,
                        verdict=verdict,
                        latency_s=time.perf_counter() - started,
                    )
                    scores.append(verdict.score)
                    total_cost += float(verdict.cost_usd)
                    total_tokens += verdict.tokens_used

                    evidence.judgment(
                        f"judge.{criterion.key}",
                        score=verdict.score,
                        max_score=verdict.max_score,
                        reasoning=verdict.reasoning,
                        confidence=verdict.confidence,
                        judge=verdict.model,
                        cost_usd=verdict.cost_usd,
                        tokens_used=verdict.tokens_used,
                        weight=1.5,
                        artifacts={
                            "strengths": verdict.strengths,
                            "weaknesses": verdict.weaknesses,
                            "suggestions": verdict.suggestions,
                            "citations": verdict.citations,
                            "commands_run": verdict.raw.get("commands_run", 0),
                        },
                    )

                    evidence.artifact(
                        f"agent.transcript.{criterion.key}",
                        summary=(
                            f"{judge.name} ran {verdict.raw.get('commands_run', 0)} "
                            f"command(s) across {len(transcript)} tool call(s)."
                        ),
                        artifacts={
                            "judge": judge.name,
                            "model": verdict.model,
                            "sandbox": session.provider,
                            "isolated": session._backend.is_isolated,
                            "transcript": transcript,
                        },
                    )
        except Exception as exc:
            evidence.error("judge.agentic_sandbox_failed", f"The sandbox failed: {exc}")
            return WorkerResult(output={"available": False, "error": str(exc)}, cacheable=False)

        return WorkerResult(
            output={
                "available": bool(scores),
                "judges": len(scores),
                "mean_score": round(sum(scores) / len(scores), 2) if scores else None,
                "sandbox": session.provider,
            },
            cost_usd=total_cost,
            tokens_used=total_tokens,
            cacheable=len(scores) == len(requested),
        )

    def _facts(self, ctx: WorkerContext) -> list[dict]:
        from gradellm.core.enums import EvidenceKind
        from gradellm.evidence.models import Evidence

        rows = (
            Evidence.objects.filter(run_id=ctx.run_id)
            .with_suite_facts(ctx.criterion.key)
            .exclude(kind__in=(EvidenceKind.JUDGMENT, EvidenceKind.ERROR))
            .exclude(modality=Modality.JUDGE)
            .order_by("-weight")[:60]
        )
        return [
            {
                "key": row.key,
                "kind": row.kind,
                "summary": row.summary,
                "value": (row.value or {}).get("value"),
                "normalized": row.normalized_value,
            }
            for row in rows
        ]


def _parse_counts(output: str) -> tuple[int, int, int] | None:
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    results = list(_UNITTEST_SUMMARY.finditer(output))
    if results:
        total, details = results[-1].groups()
        statuses = dict(re.findall(r"([a-z ]+?)=(\d+)", details or ""))
        counts = {key.strip(): int(value) for key, value in statuses.items()}
        failed = sum(
            counts.get(key, 0) for key in ("failures", "errors", "unexpected successes")
        )
        skipped = counts.get("skipped", 0) + counts.get("expected failures", 0)
        return max(0, int(total) - failed - skipped), failed, skipped

    cargo = _CARGO_SUMMARY.findall(output)
    if cargo:
        passed, failed, skipped = (sum(map(int, column)) for column in zip(*cargo, strict=True))
        return passed, failed, skipped

    for line in reversed(output.splitlines()):
        line = line.strip(" =\t\r")
        if line.startswith("no tests ran in "):
            return 0, 0, 0
        if line.startswith("Tests:") or _PYTEST_SUMMARY.fullmatch(line):
            counts = {key: int(value) for value, key in re.findall(r"(\d+) (\w+)", line)}
            failed = sum(counts.get(key, 0) for key in ("failed", "error", "errors"))
            skipped = sum(
                counts.get(key, 0)
                for key in ("skipped", "xfailed", "xpassed", "todo", "pending")
            )
            return counts.get("passed", 0), failed, skipped
    return None


def _failing_names(output: str) -> list[str]:
    names = re.findall(r"^(?:FAILED|✕|✗)\s+(\S+)", output, re.M)
    names.extend(re.findall(r"^\s*---- (\S+) stdout ----", output, re.M))
    return sorted(set(names))
