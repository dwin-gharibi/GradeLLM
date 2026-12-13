from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import structlog
import yaml
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from pydantic import ValidationError

from gradellm.configuration import flags
from gradellm.configuration.defaults import deployment_defaults
from gradellm.configuration.diffing import Change, as_dicts, diff_configs, summarise
from gradellm.configuration.models import AssignmentConfigOverride, ConfigurationVersion
from gradellm.configuration.resolution import (
    deep_merge,
    invalidate,
    resolve_config,
    tenant_payload,
)
from gradellm.configuration.schemas import (
    ConfigIssue,
    GradeLLMConfig,
    cross_check,
    issues_from_validation_error,
)
from gradellm.core.exceptions import ConfigurationError
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)


class ConfigurationInvalid(ConfigurationError):
    def __init__(self, issues: list[ConfigIssue]) -> None:
        super().__init__("; ".join(str(issue) for issue in issues))
        self.issues = issues


@dataclass(slots=True)
class ConfigReport:
    valid: bool
    errors: list[ConfigIssue] = field(default_factory=list)
    warnings: list[ConfigIssue] = field(default_factory=list)
    payload: dict = field(default_factory=dict)
    resolved: GradeLLMConfig | None = None
    changes: list[Change] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "valid": self.valid,
            "errors": [issue.as_dict() for issue in self.errors],
            "warnings": [issue.as_dict() for issue in self.warnings],
            "payload": self.payload,
            "resolved": self.resolved.model_dump(mode="json") if self.resolved else None,
            "diff": as_dicts(self.changes),
        }


def normalise(payload: dict) -> tuple[dict, list[ConfigIssue]]:
    if not isinstance(payload, dict):
        return {}, [
            ConfigIssue("", f"configuration must be a mapping, got {type(payload).__name__}")
        ]
    try:
        parsed = GradeLLMConfig.model_validate(payload)
    except ValidationError as exc:
        return {}, issues_from_validation_error(exc)
    return parsed.model_dump(mode="json", exclude_unset=True), []


def validate_change(tenant, payload: dict, *, assignment=None) -> ConfigReport:
    sparse, errors = normalise(payload)
    if errors:
        return ConfigReport(valid=False, errors=errors)

    base = deployment_defaults()
    previous = tenant_payload(tenant)
    if assignment is not None:
        base = deep_merge(base, previous)
        previous = _assignment_payload(assignment)

    try:
        resolved = GradeLLMConfig.model_validate(deep_merge(base, sparse))
    except ValidationError as exc:
        return ConfigReport(
            valid=False, errors=issues_from_validation_error(exc), payload=sparse
        )

    issues = cross_check(resolved)
    if resolved.agents.native_media:
        from gradellm.agents.judge import LangGraphJudge

        if not LangGraphJudge().accepts_native_media:
            issues.append(
                ConfigIssue(
                    "agents.native_media",
                    "Configure a compatible agent model and its image or audio inputs on the API and agent worker first.",
                )
            )
    if resolved.agents.lead_profile or resolved.agents.subagents:
        from gradellm.agents.subagents import SPECIALISTS_BY_NAME
        from gradellm.graders.models import GraderProfile

        active = set(
            GraderProfile.objects.filter(tenant=tenant, is_active=True).values_list(
                "slug", flat=True
            )
        )
        lead = resolved.agents.lead_profile
        if lead and lead not in active:
            issues.append(
                ConfigIssue(
                    "agents.lead_profile",
                    "Select an active custom profile in this organization.",
                )
            )
        requested = resolved.agents.subagents
        if (
            len(set(requested)) != len(requested)
            or lead in requested
            or not set(requested) <= active | set(SPECIALISTS_BY_NAME)
        ):
            issues.append(
                ConfigIssue(
                    "agents.subagents",
                    "Use unique, active specialist names. Exclude the lead profile.",
                )
            )
    errors = [issue for issue in issues if issue.severity == "error"]
    warnings = [issue for issue in issues if issue.severity != "error"]

    return ConfigReport(
        valid=not errors,
        errors=errors,
        warnings=warnings,
        payload=sparse,
        resolved=resolved,
        changes=diff_configs(previous, sparse),
    )


def _assignment_payload(assignment) -> dict:
    override = AssignmentConfigOverride.objects.filter(assignment=assignment).first()
    return dict(override.payload) if override else {}


@transaction.atomic
def save_configuration(
    tenant,
    payload: dict,
    *,
    actor=None,
    reason: str = "",
    ip_address: str | None = None,
    restored_from: int | None = None,
) -> ConfigurationVersion:
    report = validate_change(tenant, payload)
    if not report.valid:
        raise ConfigurationInvalid(report.errors)

    current = (
        ConfigurationVersion.objects.select_for_update()
        .filter(tenant=tenant, is_active=True)
        .first()
    )
    next_version = (
        ConfigurationVersion.objects.filter(tenant=tenant).aggregate(Max("version"))[
            "version__max"
        ]
        or 0
    ) + 1

    if current is not None:
        current.is_active = False
        current.save(update_fields=["is_active", "updated_at"])

    version = ConfigurationVersion.objects.create(
        tenant=tenant,
        version=next_version,
        payload=report.payload,
        reason=reason,
        diff=as_dicts(report.changes),
        notes=[issue.as_dict() for issue in report.warnings],
        actor=actor if getattr(actor, "pk", None) else None,
        actor_label=str(actor) if actor is not None else "",
        is_active=True,
        restored_from=restored_from,
    )

    apply_to_tenant(tenant)

    record_audit(
        tenant=tenant,
        action="configuration.rolled_back" if restored_from else "configuration.updated",
        actor=actor,
        target=version,
        payload={
            "version": next_version,
            "restored_from": restored_from,
            "reason": reason,
            "diff": as_dicts(report.changes),
            "warnings": [issue.as_dict() for issue in report.warnings],
            "summary": summarise(report.changes),
        },
        ip_address=ip_address,
    )
    logger.info(
        "configuration.saved",
        tenant=tenant.slug,
        version=next_version,
        changes=len(report.changes),
    )
    return version


def merge_configuration(
    tenant,
    payload: dict,
    *,
    unset: list[str] | None = None,
    actor=None,
    reason: str = "",
    ip_address: str | None = None,
) -> ConfigurationVersion:
    merged = deep_merge(tenant_payload(tenant), payload)
    for path in unset or []:
        _remove_path(merged, path)
    return save_configuration(tenant, merged, actor=actor, reason=reason, ip_address=ip_address)


def _remove_path(payload: dict, dotted: str) -> None:
    parts = dotted.split(".")
    chain: list[tuple[dict, str]] = []
    cursor = payload
    for part in parts[:-1]:
        child = cursor.get(part)
        if not isinstance(child, dict):
            return
        chain.append((cursor, part))
        cursor = child

    cursor.pop(parts[-1], None)

    for parent, key in reversed(chain):
        if parent[key] == {}:
            del parent[key]
        else:
            break


def apply_to_tenant(tenant) -> dict:
    invalidate(tenant)
    quotas = resolve_config(tenant).quotas

    limits = {
        "submissions_per_minute": quotas.submissions_per_minute,
        "runs_per_minute": quotas.runs_per_minute,
        "requests_per_minute": quotas.requests_per_minute,
    }
    blob = dict(tenant.settings or {})
    blob["limits"] = limits
    blob["daily_budget_usd"] = quotas.daily_budget_usd

    tenant.settings = blob
    tenant.max_concurrent_runs = quotas.max_concurrent_runs
    tenant.save(update_fields=["settings", "max_concurrent_runs", "updated_at"])
    return blob


def rollback(tenant, *, version: int, actor=None, reason: str = "") -> ConfigurationVersion:
    target = ConfigurationVersion.objects.filter(tenant=tenant, version=version).first()
    if target is None:
        raise ConfigurationError(
            f"tenant '{tenant.slug}' has no configuration version {version}"
        )
    return save_configuration(
        tenant,
        dict(target.payload),
        actor=actor,
        reason=reason or f"rollback to version {version}",
        restored_from=version,
    )


@transaction.atomic
def set_assignment_override(
    assignment, payload: dict, *, actor=None, reason: str = ""
) -> AssignmentConfigOverride:
    tenant = assignment.tenant
    report = validate_change(tenant, payload, assignment=assignment)
    if not report.valid:
        raise ConfigurationInvalid(report.errors)

    override, _ = AssignmentConfigOverride.objects.update_or_create(
        assignment=assignment,
        defaults={
            "tenant": tenant,
            "payload": report.payload,
            "reason": reason,
            "updated_by": actor if getattr(actor, "pk", None) else None,
        },
    )
    invalidate(tenant)
    record_audit(
        tenant=tenant,
        action="configuration.assignment_override",
        actor=actor,
        target=override,
        payload={
            "assignment": assignment.slug,
            "reason": reason,
            "diff": as_dicts(report.changes),
            "summary": summarise(report.changes),
        },
    )
    return override


def clear_assignment_override(assignment, *, actor=None) -> int:
    tenant = assignment.tenant
    deleted, _ = AssignmentConfigOverride.objects.filter(assignment=assignment).delete()
    if deleted:
        invalidate(tenant)
        record_audit(
            tenant=tenant,
            action="configuration.assignment_override_cleared",
            actor=actor,
            target=assignment,
            payload={"assignment": assignment.slug},
        )
    return deleted


def history(tenant, *, limit: int = 50) -> list[dict]:
    versions = ConfigurationVersion.objects.filter(tenant=tenant).order_by("-version")[:limit]
    return [
        {
            "version": version.version,
            "created_at": version.created_at.isoformat(),
            "actor": version.actor_label,
            "reason": version.reason,
            "is_active": version.is_active,
            "restored_from": version.restored_from,
            "checksum": version.checksum,
            "changes": len(version.diff or []),
            "summary": summarise(
                [Change(**entry) for entry in (version.diff or [])],
            ),
        }
        for version in versions
    ]


def diff_versions(tenant, *, from_version: int, to_version: int | None = None) -> list[Change]:
    before = ConfigurationVersion.objects.filter(tenant=tenant, version=from_version).first()
    if before is None:
        raise ConfigurationError(f"no configuration version {from_version}")

    if to_version is None:
        after_payload = tenant_payload(tenant)
    else:
        after = ConfigurationVersion.objects.filter(tenant=tenant, version=to_version).first()
        if after is None:
            raise ConfigurationError(f"no configuration version {to_version}")
        after_payload = after.payload

    return diff_configs(dict(before.payload), dict(after_payload))


def export_yaml(tenant, *, resolved: bool = False) -> str:
    if resolved:
        payload = resolve_config(tenant).model_dump(mode="json")
        header = f"# Resolved configuration for {tenant.slug} - deployment defaults included.\n"
    else:
        payload = tenant_payload(tenant)
        header = f"# Configuration overrides for {tenant.slug}. Anything absent is inherited.\n"
    return header + yaml.safe_dump(payload, sort_keys=True, allow_unicode=True)


def import_yaml(tenant, text: str, *, actor=None, reason: str = "") -> ConfigurationVersion:
    try:
        payload = yaml.safe_load(text) or {}
    except yaml.YAMLError as exc:
        raise ConfigurationInvalid([ConfigIssue("", f"invalid YAML: {exc}")]) from exc
    if not isinstance(payload, dict):
        raise ConfigurationInvalid(
            [ConfigIssue("", "the imported document must be a mapping of sections")]
        )
    return save_configuration(
        tenant, payload, actor=actor, reason=reason or "imported from YAML"
    )


_RETENTION_TARGETS = (
    ("evidence", "evidence_days", "gradellm.evidence.models", "Evidence"),
    ("runs", "run_days", "gradellm.evaluation.models", "EvaluationRun"),
    ("submissions", "submission_days", "gradellm.submissions.models", "Submission"),
    ("audit_logs", "audit_days", "gradellm.tenancy.models", "AuditLog"),
)


def _retention_queryset(tenant, module: str, name: str, days: int):
    import importlib

    model = getattr(importlib.import_module(module), name)
    cutoff = timezone.now() - timedelta(days=days)
    return model.objects.filter(tenant=tenant, created_at__lt=cutoff), cutoff


def retention_plan(tenant) -> dict:
    retention = resolve_config(tenant).retention
    plan: dict = {"purge_enabled": retention.purge_enabled, "targets": {}}
    for label, field_name, module, name in _RETENTION_TARGETS:
        days = getattr(retention, field_name)
        if days is None:
            plan["targets"][label] = {"days": None, "expired": 0}
            continue
        queryset, cutoff = _retention_queryset(tenant, module, name, days)
        plan["targets"][label] = {
            "days": days,
            "cutoff": cutoff.isoformat(),
            "expired": queryset.count(),
        }
    return plan


def purge_expired(tenant, *, dry_run: bool = True, actor=None) -> dict:
    plan = retention_plan(tenant)
    if not plan["purge_enabled"]:
        return {**plan, "purged": {}, "refused": "retention.purge_enabled is off"}
    if not flags.is_enabled(flags.RETENTION_PURGE.key, tenant):
        return {
            **plan,
            "purged": {},
            "refused": f"the {flags.RETENTION_PURGE.key} feature flag is off",
        }
    if dry_run:
        return {**plan, "purged": {}, "refused": "dry run"}

    retention = resolve_config(tenant).retention
    purged: dict[str, int] = {}
    for label, field_name, module, name in _RETENTION_TARGETS:
        days = getattr(retention, field_name)
        if days is None:
            continue
        queryset, _ = _retention_queryset(tenant, module, name, days)
        deleted, _details = queryset.delete()
        purged[label] = deleted

    record_audit(
        tenant=tenant,
        action="retention.purged",
        actor=actor,
        target=tenant,
        payload={
            "purged": purged,
            "windows": {k: v["days"] for k, v in plan["targets"].items()},
        },
    )
    logger.warning("retention.purged", tenant=tenant.slug, **purged)
    return {**plan, "purged": purged, "refused": ""}
