from __future__ import annotations

from typing import Any

import structlog
from django.core.cache import cache

from gradellm.configuration import flags
from gradellm.configuration.defaults import deployment_defaults
from gradellm.configuration.schemas import GradeLLMConfig
from gradellm.core.enums import Modality
from gradellm.core.hashing import stable_hash

logger = structlog.get_logger(__name__)

DEPLOYMENT = "deployment"
TENANT = "tenant"
ASSIGNMENT = "assignment"

_GENERATION_PREFIX = "config:generation"


def deep_merge(base: dict, overlay: dict) -> dict:
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def tenant_payload(tenant) -> dict:
    from gradellm.configuration.models import ConfigurationVersion

    version = (
        ConfigurationVersion.objects.filter(tenant=tenant, is_active=True)
        .order_by("-version")
        .first()
    )
    return dict(version.payload) if version else {}


def assignment_payload(assignment) -> dict:
    if assignment is None:
        return {}
    if not flags.is_enabled(
        flags.ASSIGNMENT_OVERRIDES.key, getattr(assignment, "tenant", None)
    ):
        return {}

    from gradellm.configuration.models import AssignmentConfigOverride

    override = AssignmentConfigOverride.objects.filter(assignment=assignment).first()
    return dict(override.payload) if override else {}


def layers(tenant, assignment=None) -> dict[str, dict]:
    return {
        DEPLOYMENT: deployment_defaults(),
        TENANT: tenant_payload(tenant),
        ASSIGNMENT: assignment_payload(assignment),
    }


def resolve_config(tenant, assignment=None) -> GradeLLMConfig:
    return _resolved_layers(tenant, assignment)[0]


def _resolved_layers(tenant, assignment):
    defaults = deployment_defaults()
    key = _cache_key(tenant, assignment, defaults)
    overrides = _cache_get(key)
    missed = overrides is None
    if missed:
        overrides = deep_merge(tenant_payload(tenant), assignment_payload(assignment))
    config = GradeLLMConfig.model_validate(deep_merge(defaults, overrides))
    if missed:
        _cache_set(key, overrides)
    return config, overrides


def source_map(tenant, assignment=None) -> dict[str, str]:
    stack = layers(tenant, assignment)
    sources: dict[str, str] = {}
    for layer in (DEPLOYMENT, TENANT, ASSIGNMENT):
        for path in _leaf_paths(stack[layer]):
            sources[path] = layer
    return sources


def _leaf_paths(payload: dict, prefix: str = "") -> list[str]:
    paths: list[str] = []
    for key, value in payload.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            paths.extend(_leaf_paths(value, f"{path}."))
        else:
            paths.append(path)
    return paths


def run_options_for(tenant, assignment=None, *, rubric=None) -> dict:
    config, overrides = _resolved_layers(tenant, assignment)
    grading, judges = config.grading, config.judges

    panel = judges.panel[: judges.max_panel_size]
    agentic = judges.agentic_panel[: judges.max_panel_size]

    media = {} if judges.media_mode == "deployment" else {"media_mode": judges.media_mode}
    worker_config: dict[str, dict] = {
        "judge.panel": {"judges": panel, "parallelism": judges.parallelism, **media},
        "judge.stage": {
            "parallelism": judges.parallelism,
            "share_previous_scores": judges.share_previous_scores,
            **media,
        },
    }
    if overrides.get("agents"):
        worker_config["agent.langgraph"] = {
            "team": config.agents.model_dump(
                mode="json", exclude=set() if config.agents.native_media else {"native_media"}
            )
        }
        if config.agents.enabled:
            worker_config["agent.langgraph"]["langgraph"] = True
    if agentic:
        worker_config["judge.agentic"] = {"agentic_judges": agentic}

    return {
        "max_panel_size": judges.max_panel_size,
        "budget_usd": grading.run_budget_usd,
        "step_timeout_s": grading.step_timeout_s,
        "no_cache": not grading.enable_step_cache,
        "judge_mode": (
            rubric.judge_mode
            if rubric
            and ("judge_mode" not in overrides.get("grading", {}) or rubric.is_pipeline)
            else grading.judge_mode
        ),
        "seed": grading.seed,
        "exclude_workers": list(grading.excluded_workers),
        "worker_config": worker_config,
        "sandbox": overrides.get("sandbox", {}),
    }


def sandbox_limits_for(tenant, assignment=None):
    from gradellm.sandbox.base import SandboxLimits

    sandbox = resolve_config(tenant, assignment).sandbox
    return SandboxLimits(
        timeout_s=sandbox.timeout_s,
        memory_mb=sandbox.memory_mb,
        cpus=sandbox.cpus,
        network=sandbox.network,
        max_commands=sandbox.max_commands,
    )


def sandbox_provider_for(tenant, assignment=None) -> str | None:
    from gradellm.sandbox.base import sandbox_registry

    sandbox = resolve_config(tenant, assignment).sandbox
    if sandbox.provider in ("", "none", "disabled"):
        return None

    provider = sandbox_registry.try_get(sandbox.provider)
    if provider is None or not provider.is_available():
        return None
    if not provider.is_isolated and not sandbox.allow_unisolated:
        return None
    return sandbox.provider


_ALWAYS_AVAILABLE = (Modality.RULE, Modality.STATIC, Modality.HUMAN, Modality.DERIVED)


def modality_availability(config: GradeLLMConfig) -> dict[str, str]:
    from gradellm.judges.base import judge_available, judge_registry
    from gradellm.media.base import ocr_registry, stt_registry
    from gradellm.sandbox.base import sandbox_registry

    availability = dict.fromkeys(_ALWAYS_AVAILABLE, "")

    provider_name = config.sandbox.provider
    if provider_name in ("", "none", "disabled"):
        availability[Modality.EXECUTION] = (
            "no sandbox provider is configured, so nothing can be executed"
        )
    else:
        provider = sandbox_registry.try_get(provider_name)
        if provider is None:
            availability[Modality.EXECUTION] = (
                f"sandbox provider {provider_name!r} is not registered"
            )
        elif provider.last_availability() is False:
            availability[Modality.EXECUTION] = (
                f"the {provider_name!r} sandbox is unavailable on this instance"
            )
        elif not provider.is_isolated and not config.sandbox.allow_unisolated:
            availability[Modality.EXECUTION] = (
                f"the {provider_name!r} sandbox does not isolate untrusted code and "
                "sandbox.allow_unisolated is false"
            )
        else:
            availability[Modality.EXECUTION] = ""

    usable_judges = [
        name
        for name in config.judges.panel
        if (judge := judge_registry.try_get(name)) is not None and judge_available(judge)
    ]
    availability[Modality.JUDGE] = (
        ""
        if usable_judges
        else (
            f"none of the configured judges ({', '.join(config.judges.panel) or 'none'}) "
            "are registered and usable in this deployment"
        )
    )

    vision_judges = [
        name
        for name in config.judges.panel
        if (judge := judge_registry.try_get(name)) is not None
        and judge_available(judge)
        and judge.supports_vision
    ]
    ocr = [p for p in ocr_registry.all() if p.is_available()]
    availability[Modality.VISION] = (
        ""
        if vision_judges or ocr
        else "no vision-capable judge and no OCR provider are available"
    )

    external = ocr + [p for p in stt_registry.all() if p.is_available()]
    availability[Modality.EXTERNAL] = (
        "" if external else "no OCR or speech provider is available in this deployment"
    )

    return availability


def unavailable_modalities(config: GradeLLMConfig) -> dict[str, str]:
    return {name: reason for name, reason in modality_availability(config).items() if reason}


def invalidate(tenant) -> None:
    key = f"{_GENERATION_PREFIX}:{tenant.id}"
    try:
        cache.add(key, _seed_generation(tenant), timeout=None)
        cache.incr(key)
    except Exception:
        logger.warning("config.cache_unavailable", tenant=getattr(tenant, "slug", ""))


def _seed_generation(tenant) -> int:
    from django.db.models import Max

    from gradellm.configuration.models import ConfigurationVersion

    highest = ConfigurationVersion.objects.filter(tenant=tenant).aggregate(Max("version"))[
        "version__max"
    ]
    return (highest or 0) + 1


def _generation(tenant) -> int:
    key = f"{_GENERATION_PREFIX}:{tenant.id}"
    try:
        value = cache.get(key)
        if value is None:
            seed = _seed_generation(tenant)
            cache.add(key, seed, timeout=None)
            value = cache.get(key) or seed
        return int(value)
    except Exception:
        return 0


def _cache_key(tenant, assignment, defaults) -> str:
    assignment_id = getattr(assignment, "id", "") or ""
    return f"config:v2:{tenant.id}:{assignment_id}:{_generation(tenant)}:{flags.generation()}:{stable_hash(defaults)}"


def _cache_get(key: str) -> dict | None:
    try:
        value = cache.get(key)
    except Exception:
        return None
    return value if isinstance(value, dict) else None


PAYLOAD_TTL_S = 120


def _cache_set(key: str, value: dict[str, Any]) -> None:
    try:
        cache.set(key, value, timeout=PAYLOAD_TTL_S)
    except Exception:
        logger.warning("config.cache_unavailable")
