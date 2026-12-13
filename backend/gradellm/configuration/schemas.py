from __future__ import annotations

import difflib
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from gradellm.core.enums import JudgeMode, Modality, Severity

NOTIFIABLE_EVENTS: frozenset[str] = frozenset(
    {"run.completed", "run.needs_review", "grade.released", "submission.received"}
)

MODALITIES: frozenset[str] = frozenset(Modality.values)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _suggest(name: str, options: list[str]) -> str:
    close = difflib.get_close_matches(name, options, n=1, cutoff=0.6)
    return f" - did you mean {close[0]!r}?" if close else ""


def _check_names(values: list[str], registry, label: str) -> list[str]:
    available = registry.names()
    if not available:
        return values
    for name in values:
        if name not in available:
            raise ValueError(
                f"unknown {label} {name!r}{_suggest(name, available)}. "
                f"Available: {', '.join(available)}"
            )
    return values


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


class GradingSection(Section):
    run_budget_usd: float | None = Field(default=None, ge=0)
    step_timeout_s: int = Field(default=180, ge=5, le=3600)
    enable_step_cache: bool = True
    judge_mode: str = JudgeMode.BALANCED
    excluded_workers: list[str] = Field(default_factory=list)
    seed: int = Field(default=0, ge=0)

    @field_validator("judge_mode")
    @classmethod
    def _known_mode(cls, value: str) -> str:
        if value not in JudgeMode.values:
            raise ValueError(
                f"unknown judge mode {value!r}{_suggest(value, list(JudgeMode.values))}. "
                f"Available: {', '.join(JudgeMode.values)}"
            )
        return value

    @field_validator("excluded_workers")
    @classmethod
    def _known_workers(cls, value: list[str]) -> list[str]:
        from gradellm.workers.base import worker_registry

        return _check_names(value, worker_registry, "worker")


class JudgesSection(Section):
    panel: list[str] = Field(default_factory=lambda: ["heuristic"], min_length=1)
    agentic_panel: list[str] = Field(default_factory=list)
    max_panel_size: int = Field(default=5, ge=1, le=12)
    parallelism: int = Field(
        default=4,
        ge=1,
        le=4,
        description="Maximum simultaneous model calls in each panel or pipeline stage.",
    )
    share_previous_scores: bool = Field(
        default=True,
        description="Give each pipeline stage the scores from the preceding stage.",
    )
    media_mode: Literal["deployment", "native", "sampled"] = "deployment"

    @field_validator("panel", "agentic_panel")
    @classmethod
    def _known_judges(cls, value: list[str]) -> list[str]:
        from gradellm.judges.base import judge_registry

        return _check_names(value, judge_registry, "judge")


class QuotasSection(Section):
    submissions_per_minute: int = Field(default=2000, ge=1, le=1_000_000)
    runs_per_minute: int = Field(default=2000, ge=1, le=1_000_000)
    requests_per_minute: int = Field(default=60_000, ge=1, le=10_000_000)
    daily_budget_usd: float | None = Field(default=None, ge=0)
    max_concurrent_runs: int = Field(default=20, ge=1, le=10_000)


class SandboxSection(Section):
    provider: str = "none"
    allow_unisolated: bool = False
    timeout_s: int = Field(default=120, ge=1, le=3600)
    memory_mb: int = Field(default=1024, ge=64, le=131_072)
    cpus: float = Field(default=1.0, gt=0, le=64)
    network: bool = False
    max_commands: int = Field(default=60, ge=1, le=1000)

    @field_validator("provider")
    @classmethod
    def _known_provider(cls, value: str) -> str:
        from gradellm.sandbox.base import sandbox_registry

        if value in ("none", "disabled", ""):
            return value
        from gradellm.sandbox.remote_targets import is_profile_driver

        available = [name for name in sandbox_registry.names() if not is_profile_driver(name)]
        if available and value not in available:
            raise ValueError(
                f"unknown sandbox provider {value!r}{_suggest(value, available)}. "
                f"Available: none, {', '.join(available)}"
            )
        return value


class IntegrationsSection(Section):
    allowed_connectors: list[str] = Field(default_factory=list)
    notify_events: list[str] = Field(default_factory=lambda: sorted(NOTIFIABLE_EVENTS))

    @field_validator("allowed_connectors")
    @classmethod
    def _known_connectors(cls, value: list[str]) -> list[str]:
        from gradellm.integrations.base import connector_registry

        return _check_names(value, connector_registry, "connector")

    @field_validator("notify_events")
    @classmethod
    def _known_events(cls, value: list[str]) -> list[str]:
        for event in value:
            if event not in NOTIFIABLE_EVENTS:
                raise ValueError(
                    f"unknown event {event!r}{_suggest(event, sorted(NOTIFIABLE_EVENTS))}. "
                    f"Available: {', '.join(sorted(NOTIFIABLE_EVENTS))}"
                )
        return value


class NotificationsSection(Section):
    escalation_recipients: list[str] = Field(default_factory=list)
    quiet_hours_start: int | None = Field(default=None, ge=0, le=23)
    quiet_hours_end: int | None = Field(default=None, ge=0, le=23)
    defer_in_quiet_hours: bool = True
    min_severity: str = Severity.LOW

    @field_validator("escalation_recipients")
    @classmethod
    def _valid_emails(cls, value: list[str]) -> list[str]:
        for address in value:
            if not _EMAIL.match(address):
                raise ValueError(f"{address!r} is not an email address")
        return value

    @field_validator("min_severity")
    @classmethod
    def _known_severity(cls, value: str) -> str:
        if value not in Severity.values:
            raise ValueError(
                f"unknown severity {value!r}{_suggest(value, list(Severity.values))}. "
                f"Available: {', '.join(Severity.values)}"
            )
        return value


class RetentionSection(Section):
    evidence_days: int | None = Field(default=None, ge=1, le=36_500)
    run_days: int | None = Field(default=None, ge=1, le=36_500)
    submission_days: int | None = Field(default=None, ge=1, le=36_500)
    audit_days: int | None = Field(default=None, ge=1, le=36_500)
    purge_enabled: bool = False


class PrivacySection(Section):
    redact_pii_in_feedback: bool = False
    anonymise_learner_names: bool = False
    share_evidence_with_learner: bool = True
    extra_pii_patterns: list[str] = Field(default_factory=list)

    @field_validator("extra_pii_patterns")
    @classmethod
    def _compilable(cls, value: list[str]) -> list[str]:
        for pattern in value:
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(
                    f"{pattern!r} is not a valid regular expression: {exc}"
                ) from exc
        return value


class LatePolicy(Section):
    grace_hours: float = Field(default=0.0, ge=0, le=8760)
    penalty_per_day: float = Field(default=0.0, ge=0, le=1)
    max_penalty_ratio: float = Field(default=1.0, ge=0, le=1)
    zero_after_days: float | None = Field(default=None, ge=0, le=3650)


class ResubmissionPolicy(Section):
    max_attempts: int | None = Field(default=None, ge=1, le=1000)
    cooldown_minutes: int = Field(default=0, ge=0, le=100_000)
    allow_after_release: bool = True


class IntegrityPolicy(Section):
    flag_similarity: float = Field(default=0.85, ge=0, le=1)
    hold_similarity: float = Field(default=0.95, ge=0, le=1)
    action: str = "hold"
    manipulation_action: str = "zero"
    notify_instructor: bool = True

    @field_validator("action")
    @classmethod
    def _known_action(cls, value: str) -> str:
        allowed = ["flag", "hold", "zero"]
        if value not in allowed:
            raise ValueError(
                f"unknown integrity action {value!r}{_suggest(value, allowed)}. "
                f"Available: {', '.join(allowed)}"
            )
        return value

    @field_validator("manipulation_action")
    @classmethod
    def _known_manipulation_action(cls, value: str) -> str:
        allowed = ["none", "flag", "hold", "zero"]
        if value not in allowed:
            raise ValueError(
                f"unknown manipulation action {value!r}{_suggest(value, allowed)}. "
                f"Available: {', '.join(allowed)}"
            )
        return value


class AuthorshipPolicy(Section):
    enabled: bool = True
    flag_score: float = Field(default=0.45, ge=0, le=1)
    hold_score: float = Field(default=0.70, ge=0, le=1)
    action: str = "flag"

    @field_validator("action")
    @classmethod
    def _known_action(cls, value: str) -> str:
        allowed = ["none", "flag", "hold"]
        if value not in allowed:
            raise ValueError(
                f"unknown authorship action {value!r}{_suggest(value, allowed)}. "
                f"Available: {', '.join(allowed)}. Authorship detection is probabilistic, "
                "so it can hold a grade for a person to look at but never zero one."
            )
        return value


class PolicySection(Section):
    auto_release: bool = False
    respect_review_flag: bool = True
    min_release_confidence: float = Field(default=0.0, ge=0, le=1)
    max_release_disagreement: float = Field(default=1.0, ge=0, le=1)
    release_delay_minutes: int = Field(default=0, ge=0, le=20_160)
    escalate_below_confidence: float = Field(default=0.0, ge=0, le=1)
    escalate_on_worker_failure: bool = True

    late: LatePolicy = Field(default_factory=LatePolicy)
    resubmission: ResubmissionPolicy = Field(default_factory=ResubmissionPolicy)
    integrity: IntegrityPolicy = Field(default_factory=IntegrityPolicy)
    authorship: AuthorshipPolicy = Field(default_factory=AuthorshipPolicy)


class ConsoleSection(Section):
    workspace_title: str = Field(default="", max_length=60)
    accent: Literal["indigo", "teal", "blue", "plum"] = "teal"
    density: Literal["comfortable", "compact"] = "comfortable"
    dashboard_refresh_seconds: int = Field(
        default=30,
        ge=0,
        le=3600,
        description="Set to zero to turn off automatic dashboard refresh.",
    )
    runs_per_page: int = Field(default=50, ge=5, le=200)
    show_dashboard_chart: bool = True
    show_dashboard_activity: bool = True


class AgentsSection(Section):
    enabled: bool = False
    native_media: bool = False
    lead_profile: str = Field(default="", max_length=64)
    subagents: list[str] = Field(default_factory=list, max_length=12)
    max_steps: int = Field(default=40, ge=3, le=40)
    max_reflections: int = Field(default=1, ge=0, le=1)


class GradeLLMConfig(Section):
    grading: GradingSection = Field(default_factory=GradingSection)
    agents: AgentsSection = Field(default_factory=AgentsSection)
    judges: JudgesSection = Field(default_factory=JudgesSection)
    quotas: QuotasSection = Field(default_factory=QuotasSection)
    sandbox: SandboxSection = Field(default_factory=SandboxSection)
    integrations: IntegrationsSection = Field(default_factory=IntegrationsSection)
    notifications: NotificationsSection = Field(default_factory=NotificationsSection)
    retention: RetentionSection = Field(default_factory=RetentionSection)
    privacy: PrivacySection = Field(default_factory=PrivacySection)
    policy: PolicySection = Field(default_factory=PolicySection)
    console: ConsoleSection = Field(default_factory=ConsoleSection)


SECTION_NAMES: tuple[str, ...] = tuple(GradeLLMConfig.model_fields)


class ConfigIssue:
    __slots__ = ("message", "path", "severity")

    def __init__(self, path: str, message: str, severity: str = "error") -> None:
        self.path = path
        self.message = message
        self.severity = severity

    def as_dict(self) -> dict:
        return {"path": self.path, "message": self.message, "severity": self.severity}

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{self.severity} {self.path}: {self.message}>"

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message


def issues_from_validation_error(exc: ValidationError) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []
    for error in exc.errors():
        path = ".".join(str(part) for part in error["loc"])
        if error["type"] == "extra_forbidden":
            parent = ".".join(str(part) for part in error["loc"][:-1])
            known = _known_keys(parent)
            leaf = str(error["loc"][-1])
            message = f"unknown setting {leaf!r}{_suggest(leaf, known)}"
            if known:
                message += f". Known settings here: {', '.join(known)}"
        else:
            message = error["msg"]
            given = error.get("input")
            if error["type"].endswith("_type") and given is not None:
                message = f"{message} (got {type(given).__name__} {given!r})"
        issues.append(ConfigIssue(path=path, message=message))
    return issues


def _known_keys(path: str) -> list[str]:
    model: Any = GradeLLMConfig
    for part in filter(None, path.split(".")):
        field = model.model_fields.get(part) if hasattr(model, "model_fields") else None
        if field is None:
            return []
        annotation = field.annotation
        model = annotation if hasattr(annotation, "model_fields") else None
        if model is None:
            return []
    return list(model.model_fields) if hasattr(model, "model_fields") else []


def cross_check(config: GradeLLMConfig) -> list[ConfigIssue]:
    issues: list[ConfigIssue] = []

    if config.sandbox.provider not in ("none", "disabled", ""):
        from gradellm.sandbox.base import sandbox_registry

        provider = sandbox_registry.try_get(config.sandbox.provider)
        if (
            provider is not None
            and not provider.is_isolated
            and not config.sandbox.allow_unisolated
        ):
            issues.append(
                ConfigIssue(
                    "sandbox.provider",
                    f"the {config.sandbox.provider!r} provider does not isolate untrusted "
                    "code - student submissions would run with the worker's privileges. "
                    "Set sandbox.allow_unisolated to true to accept that, or choose an "
                    "isolating provider.",
                )
            )
        if provider is not None and provider.last_availability() is False:
            issues.append(
                ConfigIssue(
                    "sandbox.provider",
                    f"the {config.sandbox.provider!r} provider is configured but not "
                    "available on this instance, so no execution "
                    "evidence will be produced.",
                    severity="warning",
                )
            )

    daily = config.quotas.daily_budget_usd
    per_run = config.grading.run_budget_usd
    if daily is not None and per_run is not None and daily < per_run:
        issues.append(
            ConfigIssue(
                "quotas.daily_budget_usd",
                f"a daily budget of ${daily:.2f} is below the per-run ceiling of "
                f"${per_run:.2f}, so every run would be refused before it started.",
            )
        )

    quiet = (config.notifications.quiet_hours_start, config.notifications.quiet_hours_end)
    if (quiet[0] is None) != (quiet[1] is None):
        issues.append(
            ConfigIssue(
                "notifications.quiet_hours_start",
                "quiet hours need both a start and an end hour, or neither.",
            )
        )

    if config.retention.purge_enabled and config.retention.audit_days is not None:
        if config.retention.audit_days < 30:
            issues.append(
                ConfigIssue(
                    "retention.audit_days",
                    "an audit trail kept for fewer than 30 days cannot answer 'who "
                    "changed this last month', which is the question it exists for.",
                )
            )

    if config.policy.auto_release and not config.policy.respect_review_flag:
        issues.append(
            ConfigIssue(
                "policy.respect_review_flag",
                "auto-release with respect_review_flag off releases grades the "
                "aggregator flagged as unreliable, without anyone reading them.",
                severity="warning",
            )
        )

    if config.policy.auto_release and config.policy.min_release_confidence == 0.0:
        issues.append(
            ConfigIssue(
                "policy.min_release_confidence",
                "auto-release is on with no confidence floor, so a grade produced "
                "from almost no evidence is released like any other.",
                severity="warning",
            )
        )

    if config.policy.integrity.hold_similarity < config.policy.integrity.flag_similarity:
        issues.append(
            ConfigIssue(
                "policy.integrity.hold_similarity",
                "the hold threshold is below the flag threshold, so every flagged "
                "submission would also be held and the flag level would never be used.",
            )
        )

    if len(config.judges.panel) > config.judges.max_panel_size:
        issues.append(
            ConfigIssue(
                "judges.panel",
                f"the panel has {len(config.judges.panel)} judges but max_panel_size is "
                f"{config.judges.max_panel_size}; runs will use the first "
                f"{config.judges.max_panel_size}.",
                severity="warning",
            )
        )

    if config.grading.excluded_workers:
        excluded = set(config.grading.excluded_workers)
        if "judge.panel" in excluded and config.policy.min_release_confidence > 0.6:
            issues.append(
                ConfigIssue(
                    "grading.excluded_workers",
                    "judge.panel is excluded while min_release_confidence is above "
                    "0.6; criteria that weight judge evidence lose that coverage and "
                    "will rarely clear the floor, so nothing will auto-release.",
                    severity="warning",
                )
            )

    return issues


def field_catalogue() -> dict:
    document = GradeLLMConfig.model_json_schema()
    fields = {}

    def visit(node, path):
        if "$ref" in node:
            node = document["$defs"][node["$ref"].split("/")[-1]]
        if "properties" in node:
            for name, child in node["properties"].items():
                visit(child, f"{path}.{name}" if path else name)
            return
        value = node.get("anyOf", [node])[0]
        fields[path] = {
            key: value[key]
            for key in ("type", "enum", "minimum", "maximum", "maxLength")
            if key in value
        }
        if "description" in node:
            fields[path]["description"] = node["description"]

    visit(document, "")
    fields["grading.judge_mode"]["enum"] = list(JudgeMode.values)
    fields["notifications.min_severity"]["enum"] = list(Severity.values)
    return fields
