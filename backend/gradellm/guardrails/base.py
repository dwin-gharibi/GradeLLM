from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import structlog
from django.conf import settings

from gradellm.core.enums import Modality, Severity
from gradellm.core.exceptions import GradeLLMError
from gradellm.core.registry import Registry
from gradellm.observability import metrics

logger = structlog.get_logger(__name__)


BLOCK = "block"
REDACT = "redact"
WARN = "warn"
ACTIONS = (BLOCK, REDACT, WARN)

PRE = "pre"
POST = "post"
PHASES = (PRE, POST)

REDACTION_TEMPLATE = "[redacted: {kind}]"


class GuardrailBlocked(GradeLLMError):
    def __init__(self, finding: GuardrailFinding) -> None:
        super().__init__(finding.summary)
        self.finding = finding


@dataclass(slots=True)
class GuardrailContext:
    tenant_slug: str = ""
    run_id: str = ""
    criterion_key: str = ""
    judge: str = ""
    model: str = ""


@dataclass(slots=True)
class GuardrailFinding:
    guardrail: str
    key: str
    summary: str
    action: str = WARN
    severity: str = Severity.MEDIUM
    detail: dict = field(default_factory=dict)
    locator: dict = field(default_factory=dict)
    malfunction: bool = False

    @property
    def blocking(self) -> bool:
        return self.action == BLOCK

    def as_dict(self) -> dict:
        return {
            "guardrail": self.guardrail,
            "key": self.key,
            "summary": self.summary,
            "action": self.action,
            "severity": self.severity,
            "detail": self.detail,
            "locator": self.locator,
            "malfunction": self.malfunction,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> GuardrailFinding:
        return cls(
            guardrail=str(payload.get("guardrail", "")),
            key=str(payload.get("key", "")),
            summary=str(payload.get("summary", "")),
            action=str(payload.get("action", WARN)),
            severity=str(payload.get("severity", Severity.MEDIUM)),
            detail=dict(payload.get("detail") or {}),
            locator=dict(payload.get("locator") or {}),
            malfunction=bool(payload.get("malfunction", False)),
        )


@dataclass(slots=True)
class GuardrailResult:
    findings: list[GuardrailFinding] = field(default_factory=list)
    text: str | None = None


@dataclass(slots=True)
class GuardrailReport:
    findings: list[GuardrailFinding] = field(default_factory=list)
    text: str = ""
    redacted: bool = False

    @property
    def blocking(self) -> GuardrailFinding | None:
        for finding in self.findings:
            if finding.blocking:
                return finding
        return None

    @property
    def annotations(self) -> list[GuardrailFinding]:
        return [finding for finding in self.findings if not finding.blocking]

    def raise_if_blocked(self) -> None:
        blocking = self.blocking
        if blocking is not None:
            raise GuardrailBlocked(blocking)


@dataclass(slots=True)
class ModelResponse:
    text: str = ""
    parsed: dict | None = None
    schema: dict | None = None
    finish_reason: str = ""


@runtime_checkable
class Guardrail(Protocol):
    name: str
    version: str
    phase: str

    def inspect(self, subject: Any, context: GuardrailContext) -> GuardrailResult: ...


class BaseGuardrail:
    name: str = ""
    version: str = "0.1.0"
    phase: str = PRE
    default_action: str = WARN
    overridable: bool = True
    description: str = ""

    def action(self) -> str:
        if not self.overridable:
            return self.default_action
        configured = (getattr(settings, "GRADELLM", {}).get("GUARDRAIL_ACTIONS") or {}).get(
            self.name
        )
        if configured is None:
            return self.default_action
        if configured not in ACTIONS:
            logger.warning(
                "guardrail.unknown_action",
                guardrail=self.name,
                configured=configured,
                using=self.default_action,
            )
            return self.default_action
        return configured

    @property
    def blocks(self) -> bool:
        return self.action() == BLOCK

    def inspect(
        self, subject: Any, context: GuardrailContext
    ) -> GuardrailResult:  # pragma: no cover
        raise NotImplementedError

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{type(self).__name__} {self.name}@{self.version} {self.phase}>"


guardrail_registry: Registry[BaseGuardrail] = Registry("guardrail")


def register_guardrail(guardrail_cls: type[BaseGuardrail]) -> type[BaseGuardrail]:
    instance = guardrail_cls()
    if not instance.name:
        raise ValueError(f"{guardrail_cls.__name__} must define a name")
    if instance.phase not in PHASES:
        raise ValueError(f"{instance.name}: phase must be one of {PHASES}")
    guardrail_registry.register(
        instance.name, instance, version=instance.version, phase=instance.phase
    )
    return guardrail_cls


def enabled_names() -> list[str]:
    return list(getattr(settings, "GRADELLM", {}).get("GUARDRAILS") or [])


def chain_for(phase: str, names: list[str] | None = None) -> list[BaseGuardrail]:
    chain: list[BaseGuardrail] = []
    for name in enabled_names() if names is None else names:
        guardrail = guardrail_registry.try_get(name)
        if guardrail is None:
            logger.warning("guardrail.unknown", guardrail=name)
            continue
        if guardrail.phase == phase:
            chain.append(guardrail)
    return chain


def _inspect(
    guardrail: BaseGuardrail, subject: Any, context: GuardrailContext
) -> GuardrailResult:
    try:
        return guardrail.inspect(subject, context)
    except Exception as exc:
        logger.exception("guardrail.crashed", guardrail=guardrail.name)
        return GuardrailResult(
            findings=[
                GuardrailFinding(
                    guardrail=guardrail.name,
                    key=f"guardrail.{guardrail.name}.failed",
                    summary=(
                        f"The {guardrail.name} guardrail failed to run "
                        f"({type(exc).__name__}), so this call was not checked by it."
                    ),
                    action=WARN,
                    severity=Severity.HIGH,
                    detail={"error": str(exc)[:400]},
                    malfunction=True,
                )
            ]
        )


def run_pre_call(
    text: str, context: GuardrailContext, *, names: list[str] | None = None
) -> GuardrailReport:
    report = GuardrailReport(text=text)
    for guardrail in chain_for(PRE, names):
        result = _inspect(guardrail, report.text, context)
        report.findings.extend(result.findings)
        if result.text is not None and result.text != report.text:
            report.text = result.text
            report.redacted = True
        _count(guardrail, result)
    return report


def run_post_call(
    response: ModelResponse, context: GuardrailContext, *, names: list[str] | None = None
) -> GuardrailReport:
    report = GuardrailReport(text=response.text)
    for guardrail in chain_for(POST, names):
        result = _inspect(guardrail, response, context)
        report.findings.extend(result.findings)
        _count(guardrail, result)
    return report


def _count(guardrail: BaseGuardrail, result: GuardrailResult) -> None:
    for finding in result.findings:
        metrics.guardrail_findings.labels(guardrail=guardrail.name, action=finding.action).inc()


FINDING_WEIGHT = 0.0


def record_findings(report: GuardrailReport, evidence, *, blocked: bool = False) -> None:
    for finding in report.findings:
        if finding.malfunction or (finding.blocking and blocked):
            evidence.error(
                finding.key,
                finding.summary,
                detail={**finding.detail, "guardrail": finding.guardrail},
                locator=finding.locator,
            )
        elif finding.severity in (Severity.HIGH, Severity.CRITICAL):
            evidence.violation(
                finding.key,
                finding.summary,
                severity=finding.severity,
                modality=Modality.DERIVED,
                locator=finding.locator,
                weight=FINDING_WEIGHT,
                value={**finding.detail, "guardrail": finding.guardrail},
            )
        else:
            evidence.observation(
                finding.key,
                {**finding.detail, "guardrail": finding.guardrail, "action": finding.action},
                summary=finding.summary,
                modality=Modality.DERIVED,
                locator=finding.locator,
                weight=FINDING_WEIGHT,
            )


__all__ = [
    "ACTIONS",
    "BLOCK",
    "PHASES",
    "POST",
    "PRE",
    "REDACT",
    "REDACTION_TEMPLATE",
    "WARN",
    "BaseGuardrail",
    "Guardrail",
    "GuardrailBlocked",
    "GuardrailContext",
    "GuardrailFinding",
    "GuardrailReport",
    "GuardrailResult",
    "ModelResponse",
    "chain_for",
    "enabled_names",
    "guardrail_registry",
    "record_findings",
    "register_guardrail",
    "run_post_call",
    "run_pre_call",
]
