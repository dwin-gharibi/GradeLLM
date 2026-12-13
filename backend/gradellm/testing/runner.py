from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass, field

import structlog

from gradellm.testing.models import Expectation

logger = structlog.get_logger(__name__)

OUTPUT_LIMIT = 4000


@dataclass(slots=True)
class CaseOutcome:
    key: str
    label: str
    passed: bool
    points: float
    awarded: float
    detail: str
    exit_code: int = 0
    duration_ms: int = 0
    timed_out: bool = False
    skipped: bool = False
    blocking: bool = False
    hidden: bool = False
    stdout: str = ""
    stderr: str = ""

    def as_evidence_value(self) -> dict:
        body = {
            "key": self.key,
            "passed": self.passed,
            "points": self.points,
            "awarded": self.awarded,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "skipped": self.skipped,
        }
        if not self.hidden:
            body["stdout"] = self.stdout[:OUTPUT_LIMIT]
            body["stderr"] = self.stderr[:OUTPUT_LIMIT]
        return body


@dataclass(slots=True)
class SuiteOutcome:
    slug: str
    title: str
    criterion_key: str
    weight: float
    outcomes: list[CaseOutcome] = field(default_factory=list)
    setup_failed: bool = False
    setup_detail: str = ""

    @property
    def points(self) -> float:
        return sum(outcome.points for outcome in self.outcomes)

    @property
    def awarded(self) -> float:
        return sum(outcome.awarded for outcome in self.outcomes)

    @property
    def ratio(self) -> float:
        return self.awarded / self.points if self.points else 0.0

    @property
    def passed(self) -> list[CaseOutcome]:
        return [outcome for outcome in self.outcomes if outcome.passed]

    @property
    def failed(self) -> list[CaseOutcome]:
        return [
            outcome for outcome in self.outcomes if not outcome.passed and not outcome.skipped
        ]

    @property
    def skipped(self) -> list[CaseOutcome]:
        return [outcome for outcome in self.outcomes if outcome.skipped]

    @property
    def blocking_failures(self) -> list[CaseOutcome]:
        return [outcome for outcome in self.failed if outcome.blocking]


def run_suite(suite, session, *, cases=None) -> SuiteOutcome:
    outcome = SuiteOutcome(
        slug=suite.slug,
        title=suite.title,
        criterion_key=suite.criterion_key,
        weight=suite.weight,
    )

    if suite.setup_command.strip():
        setup = session.exec(
            _wrap(suite, suite.setup_command), timeout_s=min(suite.timeout_s, 600)
        )
        if not setup.ok:
            outcome.setup_failed = True
            outcome.setup_detail = (
                f"exit {setup.exit_code}: {(setup.stderr or setup.stdout).strip()[:400]}"
            )

    stop = False
    for case in cases if cases is not None else suite.cases.all():
        if not case.is_active:
            continue
        if stop or outcome.setup_failed:
            outcome.outcomes.append(
                CaseOutcome(
                    key=case.key,
                    label=case.label,
                    passed=False,
                    points=case.points,
                    awarded=0.0,
                    detail=(
                        "not run: the suite's setup command failed"
                        if outcome.setup_failed
                        else "not run: an earlier case failed and the suite stops on failure"
                    ),
                    skipped=True,
                    blocking=case.is_blocking,
                    hidden=case.hidden,
                )
            )
            continue

        outcome.outcomes.append(_run_case(suite, case, session))
        if suite.stop_on_failure and not outcome.outcomes[-1].passed:
            stop = True

    return outcome


def _run_case(suite, case, session) -> CaseOutcome:
    command = _wrap(suite, case.command, stdin=case.stdin)
    result = session.exec(command, timeout_s=case.effective_timeout_s)

    passed, detail = _evaluate(case, result, session, suite)
    return CaseOutcome(
        key=case.key,
        label=case.label,
        passed=passed,
        points=case.points,
        awarded=case.points if passed else 0.0,
        detail=detail,
        exit_code=result.exit_code,
        duration_ms=result.duration_ms,
        timed_out=result.timed_out,
        blocking=case.is_blocking,
        hidden=case.hidden,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def _wrap(suite, command: str, *, stdin: str = "") -> str:
    parts: list[str] = []
    if suite.working_directory.strip():
        parts.append(f"cd {shlex.quote(suite.working_directory.strip())}")
    for key, value in (suite.environment or {}).items():
        parts.append(f"export {_env_name(key)}={shlex.quote(str(value))}")
    body = command.strip()
    if stdin:
        body = f"printf %s {shlex.quote(stdin)} | ( {body} )"
    parts.append(body)
    return " && ".join(parts)


def _env_name(key: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", str(key))
    return cleaned if not cleaned[:1].isdigit() else f"_{cleaned}"


def _evaluate(case, result, session, suite) -> tuple[bool, str]:
    if result.timed_out:
        return False, f"timed out after {case.effective_timeout_s}s"

    expectation = case.expectation
    stdout = result.stdout
    stderr = result.stderr

    if expectation == Expectation.EXIT_CODE:
        if result.exit_code == case.expected_exit_code:
            return True, f"exited {result.exit_code} as expected"
        return False, (
            f"exited {result.exit_code}, expected {case.expected_exit_code}"
            + (f": {stderr.strip()[:300]}" if stderr.strip() else "")
        )

    if expectation == Expectation.STDOUT_EQUALS:
        if stdout.strip() == case.expected.strip():
            return True, "output matched exactly"
        return False, f"expected {case.expected.strip()[:200]!r}, got {stdout.strip()[:200]!r}"

    if expectation == Expectation.STDOUT_CONTAINS:
        if case.expected in stdout:
            return True, f"output contained {case.expected[:80]!r}"
        return False, f"output did not contain {case.expected[:120]!r}"

    if expectation == Expectation.STDERR_CONTAINS:
        if case.expected in stderr:
            return True, f"stderr contained {case.expected[:80]!r}"
        return False, f"stderr did not contain {case.expected[:120]!r}"

    if expectation == Expectation.STDOUT_MATCHES:
        try:
            pattern = re.compile(case.expected)
        except re.error as exc:
            return False, f"the expectation is not a valid pattern: {exc}"
        match = pattern.search(stdout)
        if match:
            return True, f"output matched {case.expected[:80]!r} at {match.start()}"
        return False, f"output did not match {case.expected[:120]!r}"

    if expectation == Expectation.JSON_EQUALS:
        try:
            actual = json.loads(stdout)
        except (json.JSONDecodeError, ValueError) as exc:
            return False, f"output is not JSON: {exc}"
        try:
            wanted = json.loads(case.expected)
        except (json.JSONDecodeError, ValueError) as exc:
            return False, f"the expectation is not JSON: {exc}"
        if actual == wanted:
            return True, "output parsed to the expected JSON"
        return (
            False,
            f"parsed to {json.dumps(actual)[:200]}, expected {json.dumps(wanted)[:200]}",
        )

    if expectation == Expectation.FILE_EXISTS:
        target = case.expected.strip()
        probe = session.exec(_wrap(suite, f"test -e {shlex.quote(target)}"), timeout_s=15)
        if probe.exit_code == 0:
            return True, f"{target} exists"
        return False, f"{target} does not exist after the command ran"

    return False, f"unknown expectation {expectation!r}"


__all__ = ["CaseOutcome", "SuiteOutcome", "run_suite"]
