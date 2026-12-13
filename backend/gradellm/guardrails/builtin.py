from __future__ import annotations

from django.conf import settings

from gradellm.core.enums import Severity
from gradellm.guardrails import credentials, injection, pii, responses, verdicts
from gradellm.guardrails.base import (
    BLOCK,
    POST,
    PRE,
    REDACT,
    REDACTION_TEMPLATE,
    WARN,
    BaseGuardrail,
    GuardrailContext,
    GuardrailFinding,
    GuardrailResult,
    ModelResponse,
    register_guardrail,
)


@register_guardrail
class PIIGuardrail(BaseGuardrail):
    name = "pii"
    version = "0.1.0"
    phase = PRE
    default_action = REDACT
    description = "Detects emails, phone numbers and national identifiers in submission text."

    def inspect(self, subject: str, context: GuardrailContext) -> GuardrailResult:
        detections = pii.detect(subject)
        if not detections:
            return GuardrailResult()

        action = self.action()
        tally = pii.counts(detections)
        total = sum(tally.values())
        summary = (
            f"{total} piece(s) of personal data were found in the submission text "
            f"({', '.join(f'{count} {kind}' for kind, count in sorted(tally.items()))})"
        )
        summary += {
            REDACT: " and were removed before the text was sent to a model.",
            BLOCK: ", so this criterion was not sent to a model.",
            WARN: ". The text was sent to the model unchanged.",
        }.get(action, ".")

        finding = GuardrailFinding(
            guardrail=self.name,
            key="guardrail.pii",
            summary=summary,
            action=action,
            severity=Severity.MEDIUM,
            detail={
                "counts": tally,
                "spans": [
                    {"kind": d.kind, "start": d.start, "end": d.end} for d in detections[:50]
                ],
            },
        )
        text = pii.redact(subject, detections, REDACTION_TEMPLATE) if action == REDACT else None
        return GuardrailResult(findings=[finding], text=text)


@register_guardrail
class CredentialGuardrail(BaseGuardrail):
    name = "credentials"
    version = "0.1.0"
    phase = PRE
    default_action = REDACT
    description = "Removes API keys, tokens and private keys before text reaches a model."

    def inspect(self, subject: str, context: GuardrailContext) -> GuardrailResult:
        findings = credentials.detect(subject)
        if not findings:
            return GuardrailResult()

        action = self.action()
        tally = credentials.counts(findings)
        total = sum(tally.values())
        summary = (
            f"{total} credential(s) were found in the submission text "
            f"({', '.join(f'{count} {kind}' for kind, count in sorted(tally.items()))})"
        )
        summary += {
            REDACT: (
                " and were removed before the text was sent to a model. Treat "
                "them as exposed and rotate them."
            ),
            BLOCK: ", so this criterion was not sent to a model. Rotate them.",
            WARN: (
                ". The text was sent to the model unchanged, so they have left "
                "this system. Rotate them."
            ),
        }.get(action, ".")

        finding = GuardrailFinding(
            guardrail=self.name,
            key="guardrail.credentials",
            summary=summary,
            action=action,
            severity=Severity.HIGH,
            detail={
                "counts": tally,
                "spans": [
                    {"kind": f.kind, "start": f.start, "end": f.end} for f in findings[:50]
                ],
            },
        )
        text = (
            credentials.redact(subject, findings, REDACTION_TEMPLATE)
            if action == REDACT
            else None
        )
        return GuardrailResult(findings=[finding], text=text)


@register_guardrail
class PromptInjectionGuardrail(BaseGuardrail):
    name = "prompt_injection"
    version = "0.1.0"
    phase = PRE
    default_action = REDACT
    description = "Flags submission text that tries to instruct or override the judge."

    @property
    def threshold(self) -> float:
        return float(
            getattr(settings, "GRADELLM", {}).get(
                "PROMPT_INJECTION_THRESHOLD", injection.DEFAULT_THRESHOLD
            )
        )

    def inspect(self, subject: str, context: GuardrailContext) -> GuardrailResult:
        matches = injection.scan(subject)
        confidence = injection.score(matches)
        if confidence < self.threshold:
            return GuardrailResult()

        action = self.action()
        patterns = sorted({match.pattern.key for match in matches})
        descriptions = sorted({match.pattern.description for match in matches})
        lines = sorted({match.line for match in matches})

        finding = GuardrailFinding(
            guardrail=self.name,
            key="guardrail.prompt_injection",
            summary=(
                "The submission text contains instructions aimed at the grading model "
                f"({'; '.join(descriptions)})"
                + {
                    REDACT: ". They were removed before the text reached a judge.",
                    BLOCK: ", so this criterion was not sent to a model.",
                    WARN: ". They were sent to the judge unchanged.",
                }.get(action, ".")
            ),
            action=action,
            severity=Severity.CRITICAL,
            detail={"patterns": patterns, "score": round(confidence, 2), "lines": lines[:50]},
            locator={"lines": lines[:50]},
        )
        text = (
            injection.redact(subject, matches, REDACTION_TEMPLATE) if action == REDACT else None
        )
        return GuardrailResult(findings=[finding], text=text)


@register_guardrail
class RefusalGuardrail(BaseGuardrail):
    name = "refusal"
    version = "0.1.0"
    phase = POST
    default_action = BLOCK
    overridable = False
    description = "Detects a model declining to answer, so it is not read as a zero."

    def inspect(self, subject: ModelResponse, context: GuardrailContext) -> GuardrailResult:
        refusal = responses.looks_like_refusal(
            subject.text, parsed=subject.parsed, finish_reason=subject.finish_reason
        )
        if refusal is None:
            return GuardrailResult()

        return GuardrailResult(
            findings=[
                GuardrailFinding(
                    guardrail=self.name,
                    key="guardrail.refusal",
                    summary=(
                        f"{context.judge or 'The judge'} did not produce a verdict: "
                        f"{refusal.reason}. This criterion has one fewer opinion behind "
                        "it; it has not been marked down."
                    ),
                    action=BLOCK,
                    severity=Severity.HIGH,
                    detail={
                        "reason": refusal.reason,
                        "signal": refusal.evidence,
                        "model": context.model,
                    },
                )
            ]
        )


@register_guardrail
class SchemaConformanceGuardrail(BaseGuardrail):
    name = "schema_conformance"
    version = "0.1.0"
    phase = POST
    default_action = BLOCK
    overridable = False
    description = "Verifies the response matches the requested verdict schema."

    def inspect(self, subject: ModelResponse, context: GuardrailContext) -> GuardrailResult:
        if subject.parsed is None:
            return GuardrailResult()

        issues = responses.check_schema(subject.parsed, subject.schema)
        if not issues:
            return GuardrailResult()

        critical = [issue for issue in issues if issue.critical]
        findings: list[GuardrailFinding] = []

        if critical:
            findings.append(
                GuardrailFinding(
                    guardrail=self.name,
                    key="guardrail.schema_violation",
                    summary=(
                        f"{context.judge or 'The judge'} returned a response that cannot be "
                        "scored: "
                        + "; ".join(f"'{i.field or 'response'}' {i.problem}" for i in critical)
                        + ". No mark was derived from it."
                    ),
                    action=BLOCK,
                    severity=Severity.HIGH,
                    detail={
                        "issues": [{"field": i.field, "problem": i.problem} for i in critical],
                        "model": context.model,
                    },
                )
            )

        minor = [issue for issue in issues if not issue.critical]
        if minor:
            findings.append(
                GuardrailFinding(
                    guardrail=self.name,
                    key="guardrail.schema_drift",
                    summary=(
                        f"{context.judge or 'The judge'} returned a usable verdict that "
                        f"departs from the requested schema in {len(minor)} place(s): "
                        + "; ".join(f"'{i.field}' {i.problem}" for i in minor[:6])
                        + "."
                    ),
                    action=WARN,
                    severity=Severity.LOW,
                    detail={
                        "issues": [
                            {"field": i.field, "problem": i.problem} for i in minor[:20]
                        ],
                        "model": context.model,
                    },
                )
            )

        return GuardrailResult(findings=findings)


__all__ = [
    "CredentialGuardrail",
    "PIIGuardrail",
    "PromptInjectionGuardrail",
    "RefusalGuardrail",
    "SchemaConformanceGuardrail",
]


@register_guardrail
class VerdictSteeringGuardrail(BaseGuardrail):
    name = "verdict_steering"
    version = "0.1.0"
    phase = POST
    default_action = BLOCK
    overridable = False
    description = "Reads the verdict for signs the judge did what the submission told it to."

    def inspect(self, subject: ModelResponse, context: GuardrailContext) -> GuardrailResult:
        if not isinstance(subject.parsed, dict):
            return GuardrailResult()

        found = verdicts.steered(subject.parsed)
        if not found:
            return GuardrailResult()

        first = found[0]
        return GuardrailResult(
            findings=[
                GuardrailFinding(
                    guardrail=self.name,
                    key="guardrail.verdict_steering",
                    summary=(
                        f"{context.judge or 'The judge'} wrote a verdict that reads as "
                        f"though the work instructed it: {first.detail}. The mark was "
                        "not used, and the submission is held for a person to read."
                    ),
                    action=BLOCK,
                    severity=Severity.CRITICAL,
                    detail={
                        "signals": [
                            {"key": f.key, "detail": f.detail, "excerpt": f.excerpt[:200]}
                            for f in found[:6]
                        ],
                        "model": context.model,
                    },
                )
            ]
        )


@register_guardrail
class VerdictGroundingGuardrail(BaseGuardrail):
    name = "verdict_grounding"
    version = "0.1.0"
    phase = POST
    default_action = WARN
    description = (
        "Flags a top mark with nothing behind it, or one its own reasoning contradicts."
    )

    def inspect(self, subject: ModelResponse, context: GuardrailContext) -> GuardrailResult:
        if not isinstance(subject.parsed, dict):
            return GuardrailResult()

        found = verdicts.ungrounded(subject.parsed, max_score=self._max_score(subject))
        if not found:
            return GuardrailResult()

        action = self.action()
        first = found[0]
        return GuardrailResult(
            findings=[
                GuardrailFinding(
                    guardrail=self.name,
                    key=first.key.replace("verdict.", "guardrail."),
                    summary=(
                        f"{context.judge or 'The judge'} returned {first.detail}"
                        + (
                            ". The mark was not used."
                            if action == BLOCK
                            else ". The mark stands, and this is on the record behind it."
                        )
                    ),
                    action=action,
                    severity=Severity.MEDIUM,
                    detail={
                        "signals": [{"key": f.key, "detail": f.detail} for f in found],
                        "model": context.model,
                    },
                )
            ]
        )

    @staticmethod
    def _max_score(subject: ModelResponse) -> float:
        schema = subject.schema or {}
        score = (schema.get("properties") or {}).get("score") or {}
        try:
            return float(score.get("maximum") or 100.0)
        except (TypeError, ValueError):
            return 100.0
