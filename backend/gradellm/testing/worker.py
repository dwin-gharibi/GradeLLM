from __future__ import annotations

import structlog

from gradellm.core.enums import Modality, Severity
from gradellm.core.hashing import stable_hash
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker

logger = structlog.get_logger(__name__)


@register_worker
class DefinedTestWorker(BaseWorker):
    name = "tests.defined"
    version = "0.4.0"
    scope = "submission"
    pool = "runner"
    produces = (
        "tests.defined.pass_ratio",
        "tests.defined.passed",
        "tests.defined.failed",
        "tests.defined.case",
        "tests.defined.blocked",
    )
    estimated_duration_s = 90

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        selected = self._suites(ctx)
        if selected is None:
            evidence.observation(
                "tests.defined.changed",
                {},
                summary="A selected test suite changed after grading was requested. No suites ran.",
                modality=Modality.EXECUTION,
            )
            return WorkerResult(output={"suites": 0, "changed": True}, cacheable=False)
        suites = [
            suite for suite in selected if any(case.is_active for case in suite.cases.all())
        ]
        if not suites:
            return WorkerResult(output={"suites": 0})

        from gradellm.sandbox.providers import session_for_worker

        session = session_for_worker(ctx)
        if session is None:
            evidence.observation(
                "tests.defined.unavailable",
                {"suites": [suite.slug for suite in suites]},
                summary=(
                    f"{len(suites)} defined test suite(s) could not run: no sandbox is "
                    "available. Nothing was assumed about them either way."
                ),
                modality=Modality.EXECUTION,
            )
            return WorkerResult(
                output={"suites": len(suites), "available": False}, cacheable=False
            )

        from gradellm.testing.runner import run_suite

        results = []
        try:
            with session:
                for suite in suites:
                    results.append(run_suite(suite, session))
        except Exception as exc:
            evidence.error(
                "tests.defined.sandbox_failed",
                f"The sandbox failed while running defined tests: {exc}",
            )
            return WorkerResult(
                output={"suites": len(suites), "error": str(exc)}, cacheable=False
            )

        total_points = 0.0
        total_awarded = 0.0
        for outcome in results:
            self._emit(outcome, evidence)
            total_points += outcome.points
            total_awarded += outcome.awarded

        ratio = total_awarded / total_points if total_points else 0.0
        logger.info(
            "tests.defined.completed",
            run=ctx.run_id,
            suites=len(results),
            ratio=round(ratio, 4),
        )

        return WorkerResult(
            output={
                "suites": len(results),
                "available": True,
                "points": total_points,
                "awarded": total_awarded,
                "pass_ratio": round(ratio, 4),
                "results_hash": stable_hash(
                    [
                        (
                            row.criterion_key,
                            row.key,
                            row.summary,
                            row.normalized_value,
                            row.weight,
                        )
                        for row in evidence.drafts
                        if row.key.startswith("tests.defined.pass_ratio.")
                    ]
                ),
            }
        )

    def _suites(self, ctx: WorkerContext) -> list | None:
        from gradellm.testing.selection import suites_for_run

        return suites_for_run(ctx.run_id)

    def cache_fields(self, ctx: WorkerContext) -> dict:
        from gradellm.sandbox.providers import sandbox_cache_identity
        from gradellm.testing.selection import suite_cache_identity

        fields = super().cache_fields(ctx)
        fields["suites"] = suite_cache_identity(ctx.run_id)
        fields["sandbox"] = sandbox_cache_identity()
        return fields

    def _emit(self, outcome, evidence: EvidenceBuilder) -> None:
        criterion = outcome.criterion_key or None

        if outcome.setup_failed:
            evidence.violation(
                f"tests.defined.setup.{outcome.slug}",
                (
                    f"The setup command for '{outcome.title}' failed, so none of its "
                    f"{len(outcome.outcomes)} case(s) ran: {outcome.setup_detail}"
                ),
                severity=Severity.HIGH,
                modality=Modality.EXECUTION,
                criterion_key=criterion,
                confidence=1.0,
            )

        for case in outcome.outcomes:
            key = f"tests.defined.case.{outcome.slug}.{case.key}"
            detail = f"{case.label}: {case.detail}"
            if case.hidden:
                status = "skipped" if case.skipped else "passed" if case.passed else "failed"
                detail = f"Hidden test {status}."
            value = {**case.as_evidence_value(), "suite": outcome.title, "hidden": case.hidden}
            if case.passed:
                evidence.satisfaction(
                    key,
                    detail,
                    modality=Modality.EXECUTION,
                    criterion_key=criterion,
                    weight=case.points,
                    value=value,
                )
            else:
                evidence.violation(
                    key,
                    detail,
                    severity=Severity.CRITICAL if case.blocking else Severity.HIGH,
                    modality=Modality.EXECUTION,
                    criterion_key=criterion,
                    weight=case.points,
                    confidence=1.0,
                    locator={"suite": outcome.slug, "case": case.key},
                    value=value,
                )

        passed = len(outcome.passed)
        failed = len(outcome.failed)
        skipped = len(outcome.skipped)

        evidence.metric(
            f"tests.defined.passed.{outcome.slug}",
            float(passed),
            summary=f"{passed} case(s) passed in '{outcome.title}'",
            modality=Modality.EXECUTION,
            criterion_key=criterion,
        )
        evidence.metric(
            f"tests.defined.failed.{outcome.slug}",
            float(failed),
            summary=f"{failed} case(s) failed in '{outcome.title}'",
            modality=Modality.EXECUTION,
            criterion_key=criterion,
        )

        evidence.metric(
            f"tests.defined.pass_ratio.{outcome.slug}",
            round(outcome.ratio, 4),
            normalized=(
                outcome.ratio
                if outcome.weight > 0 and outcome.points > 0 and not outcome.setup_failed
                else None
            ),
            summary=(
                f"'{outcome.title}': {outcome.awarded:g} of {outcome.points:g} point(s), "
                f"{passed} passed, {failed} failed"
                + (f", {skipped} not run" if skipped else "")
            ),
            modality=Modality.EXECUTION,
            criterion_key=criterion,
            weight=outcome.weight * 2.0,
            confidence=1.0,
        )

        blocking = outcome.blocking_failures
        if blocking:
            evidence.violation(
                f"tests.defined.blocked.{outcome.slug}",
                (
                    f"{len(blocking)} blocking case(s) failed in '{outcome.title}' "
                    f"({', '.join('Hidden test' if case.hidden else case.label for case in blocking[:4])}). A blocking case "
                    "is one the assignment treats as a precondition rather than a point."
                ),
                severity=Severity.CRITICAL,
                modality=Modality.EXECUTION,
                criterion_key=criterion,
                confidence=1.0,
            )


__all__ = ["DefinedTestWorker"]
