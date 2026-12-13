from __future__ import annotations

import pytest

from gradellm.configuration.policy import integrity_decision
from gradellm.core.enums import EvidenceKind, Modality, Severity
from gradellm.evidence.models import Evidence

pytestmark = pytest.mark.django_db


@pytest.fixture
def run(tenant, submission, rubric):
    from gradellm.evaluation.models import EvaluationRun

    return EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)


def injection_found(run, summary="asks the model to discard its instructions"):
    return Evidence.objects.create(
        tenant=run.tenant,
        run=run,
        key="guardrail.prompt_injection",
        kind=EvidenceKind.VIOLATION,
        summary=summary,
        severity=Severity.CRITICAL,
        modality=Modality.DERIVED,
        producer="prompt_injection",
        value={},
    )


class TestASubmissionThatTalksToTheGrader:
    def test_it_is_zeroed_by_default(self, run):
        injection_found(run)

        decision = integrity_decision(run)

        assert decision.action == "zero", (
            "text aimed at the grading model is an attempt to obtain a mark "
            "that was not earned, and the default has to cost more than it gains"
        )
        assert decision.manipulation is True
        assert "grading model" in decision.reason

    def test_it_outranks_a_similarity_finding(self, run):
        Evidence.objects.create(
            tenant=run.tenant,
            run=run,
            key="integrity.high_similarity",
            kind=EvidenceKind.VIOLATION,
            summary="88% similar to another submission",
            severity=Severity.MEDIUM,
            modality=Modality.EXTERNAL,
            producer="integrity.similarity",
            artifacts={"matches": [{"similarity": 0.88}]},
            value={},
        )
        injection_found(run)

        decision = integrity_decision(run)

        assert decision.manipulation is True, (
            "shared starter code and an instruction to the grader are not the "
            "same thing, and the deliberate one decides the outcome"
        )
        assert decision.action == "zero"

    def test_a_tenant_may_choose_to_hold_instead(self, run, settings):
        from gradellm.configuration.resolution import resolve_config

        injection_found(run)
        config = resolve_config(run.tenant)
        config.policy.integrity.manipulation_action = "hold"

        assert integrity_decision(run, config).action == "hold"

    def test_a_tenant_may_switch_it_off(self, run):
        from gradellm.configuration.resolution import resolve_config

        injection_found(run)
        config = resolve_config(run.tenant)
        config.policy.integrity.manipulation_action = "none"

        decision = integrity_decision(run, config)

        assert decision.manipulation is False
        assert decision.action == "none"

    def test_a_clean_submission_is_untouched(self, run):
        decision = integrity_decision(run)

        assert decision.manipulation is False
        assert decision.action == "none"
