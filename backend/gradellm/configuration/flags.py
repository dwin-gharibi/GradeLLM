from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog
from django.core.cache import cache

from gradellm.core.registry import Registry

if TYPE_CHECKING:
    from gradellm.configuration.models import FeatureFlag, FeatureFlagOverride

logger = structlog.get_logger(__name__)

_KEY_PATTERN = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
_GENERATION_KEY = "flags:generation"


@dataclass(frozen=True, slots=True)
class FlagSpec:
    key: str
    description: str
    default: bool = False


FLAGS: Registry[FlagSpec] = Registry("feature flag")


def declare_flag(key: str, description: str, *, default: bool = False) -> FlagSpec:
    if not _KEY_PATTERN.match(key):
        raise ValueError(
            f"invalid flag key {key!r}: use lowercase words separated by '.', '-' or '_'"
        )
    spec = FlagSpec(key=key, description=description, default=default)
    FLAGS.register(key, spec, override=True)
    return spec


ASSIGNMENT_OVERRIDES = declare_flag(
    "governance.assignment-overrides",
    "Let an assignment override the tenant's configuration. Turning this off "
    "collapses the resolution chain to two layers, which is the fastest way to "
    "undo a bad override across a whole course without editing rows.",
    default=True,
)

AUTO_RELEASE = declare_flag(
    "governance.auto-release",
    "Allow automatic grade release at all. This is the fleet-wide brake: with "
    "it off no tenant auto-releases, whatever their own policy says.",
    default=True,
)

STRICT_RUBRIC_VALIDATION = declare_flag(
    "governance.strict-rubric-validation",
    "Treat rubric warnings as errors, so a rubric that asks for evidence this "
    "deployment cannot produce is refused rather than graded at low confidence.",
    default=False,
)

RETENTION_PURGE = declare_flag(
    "governance.retention-purge",
    "Allow retention windows to actually delete data. Destructive behaviour "
    "needs two switches, one of which is not the tenant's.",
    default=False,
)


def bucket_for(key: str, subject: str) -> int:
    digest = hashlib.blake2b(f"{key}:{subject}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") % 100


def is_enabled(key: str, tenant=None) -> bool:
    spec = FLAGS.try_get(key)
    if spec is None:
        from gradellm.core.registry import RegistryError

        raise RegistryError(
            f"unknown feature flag {key!r}. Declared flags: {', '.join(FLAGS.names())}"
        )

    tenant_id = str(getattr(tenant, "id", "") or "")
    cache_key = f"flags:{generation()}:{key}:{tenant_id}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    value = _evaluate(spec, key, tenant, tenant_id)
    _cache_set(cache_key, value)
    return value


def _evaluate(spec: FlagSpec, key: str, tenant, tenant_id: str) -> bool:
    from gradellm.configuration.models import FeatureFlag, FeatureFlagOverride

    record = FeatureFlag.objects.filter(key=key).first()
    if record is None:
        return spec.default
    if record.is_killed:
        return False

    if tenant is not None:
        override = FeatureFlagOverride.objects.filter(flag=record, tenant=tenant).first()
        if override is not None:
            return override.enabled
        if record.rollout_percentage >= 100:
            return True
        if record.rollout_percentage > 0:
            if bucket_for(key, tenant_id) < record.rollout_percentage:
                return True

    return record.default_enabled


def enabled_flags(tenant=None) -> dict[str, bool]:
    return {key: is_enabled(key, tenant) for key in FLAGS.names()}


def ensure_flag(key: str) -> FeatureFlag:
    from gradellm.configuration.models import FeatureFlag

    spec = FLAGS.try_get(key)
    if spec is None:
        from gradellm.core.registry import RegistryError

        raise RegistryError(
            f"unknown feature flag {key!r}. Declared flags: {', '.join(FLAGS.names())}"
        )
    record, _ = FeatureFlag.objects.get_or_create(
        key=key,
        defaults={"description": spec.description, "default_enabled": spec.default},
    )
    return record


def set_rollout(key: str, percentage: int, *, actor_label: str = "") -> FeatureFlag:
    if not 0 <= percentage <= 100:
        raise ValueError(f"rollout percentage must be between 0 and 100, got {percentage}")
    record = ensure_flag(key)
    record.rollout_percentage = percentage
    record.save(update_fields=["rollout_percentage", "updated_at"])
    _bump_generation()
    logger.info("flag.rollout_changed", flag=key, percentage=percentage, actor=actor_label)
    return record


def set_default(key: str, enabled: bool, *, actor_label: str = "") -> FeatureFlag:
    record = ensure_flag(key)
    record.default_enabled = enabled
    record.save(update_fields=["default_enabled", "updated_at"])
    _bump_generation()
    logger.info("flag.default_changed", flag=key, enabled=enabled, actor=actor_label)
    return record


def kill(key: str, *, actor_label: str = "", killed: bool = True) -> FeatureFlag:
    record = ensure_flag(key)
    record.is_killed = killed
    record.save(update_fields=["is_killed", "updated_at"])
    _bump_generation()
    logger.warning("flag.killed" if killed else "flag.revived", flag=key, actor=actor_label)
    return record


def set_tenant_override(
    key: str, tenant, *, enabled: bool, reason: str = "", actor=None
) -> FeatureFlagOverride:
    from gradellm.configuration.models import FeatureFlagOverride
    from gradellm.tenancy.services import record_audit

    record = ensure_flag(key)
    override, _ = FeatureFlagOverride.objects.update_or_create(
        flag=record,
        tenant=tenant,
        defaults={
            "enabled": enabled,
            "reason": reason,
            "actor_label": str(actor) if actor is not None else "",
        },
    )
    _bump_generation()
    record_audit(
        tenant=tenant,
        action="feature_flag.override",
        actor=actor,
        target=record,
        payload={"flag": key, "enabled": enabled, "reason": reason},
    )
    return override


def clear_tenant_override(key: str, tenant, *, actor=None) -> int:
    from gradellm.configuration.models import FeatureFlag, FeatureFlagOverride
    from gradellm.tenancy.services import record_audit

    record = FeatureFlag.objects.filter(key=key).first()
    if record is None:
        return 0
    deleted, _ = FeatureFlagOverride.objects.filter(flag=record, tenant=tenant).delete()
    if deleted:
        _bump_generation()
        record_audit(
            tenant=tenant,
            action="feature_flag.override_cleared",
            actor=actor,
            target=record,
            payload={"flag": key},
        )
    return deleted


def flag_report() -> dict:
    from gradellm.configuration.models import FeatureFlag

    rows = {record.key: record for record in FeatureFlag.objects.all()}
    declared = []
    for key in FLAGS.names():
        spec = FLAGS.get(key)
        record = rows.get(key)
        declared.append(
            {
                "key": key,
                "description": spec.description,
                "declared_default": spec.default,
                "stored": record is not None,
                "default_enabled": record.default_enabled if record else spec.default,
                "rollout_percentage": record.rollout_percentage if record else 0,
                "is_killed": record.is_killed if record else False,
            }
        )
    return {
        "flags": declared,
        "orphaned": sorted(set(rows) - set(FLAGS.names())),
    }


def generation() -> int:
    try:
        value = cache.get(_GENERATION_KEY)
        if value is None:
            seed = secrets.randbits(62) + 1
            cache.add(_GENERATION_KEY, seed, timeout=None)
            value = cache.get(_GENERATION_KEY) or seed
        return int(value)
    except Exception:
        return 0


def _bump_generation() -> None:
    try:
        cache.set(_GENERATION_KEY, secrets.randbits(62) + 1, timeout=None)
    except Exception:
        logger.warning("flags.cache_unavailable")


def _cache_get(key: str) -> bool | None:
    try:
        value = cache.get(key)
    except Exception:
        return None
    return None if value is None else bool(value)


def _cache_set(key: str, value: bool) -> None:
    try:
        cache.set(key, value, timeout=300)
    except Exception:
        logger.warning("flags.cache_unavailable")
