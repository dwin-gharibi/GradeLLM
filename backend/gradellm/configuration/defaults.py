from __future__ import annotations

from typing import Any

from django.conf import settings

from gradellm.configuration.schemas import GradeLLMConfig, QuotasSection


def _gradellm() -> dict:
    return getattr(settings, "GRADELLM", None) or {}


def _put(target: dict, section: str, key: str, value: Any) -> None:
    if value is None:
        return
    target.setdefault(section, {})[key] = value


def deployment_defaults() -> dict:
    gradellm = _gradellm()
    payload: dict[str, dict] = {}

    _put(payload, "grading", "step_timeout_s", gradellm.get("STEP_TIMEOUT_S"))
    _put(payload, "grading", "enable_step_cache", gradellm.get("ENABLE_STEP_CACHE"))
    if "RUN_BUDGET_USD" in gradellm:
        payload.setdefault("grading", {})["run_budget_usd"] = gradellm["RUN_BUDGET_USD"]

    judges = list(gradellm.get("DEFAULT_JUDGES") or [])
    if judges:
        payload.setdefault("judges", {})["panel"] = judges
    agentic = list(gradellm.get("AGENTIC_JUDGES") or [])
    if agentic:
        payload.setdefault("judges", {})["agentic_panel"] = agentic

    from gradellm.tenancy.quotas import DEFAULT_LIMITS

    for action, limit in DEFAULT_LIMITS.items():
        if action in QuotasSection.model_fields:
            payload.setdefault("quotas", {})[action] = int(limit)
    if "TENANT_DAILY_BUDGET_USD" in gradellm:
        payload.setdefault("quotas", {})["daily_budget_usd"] = gradellm[
            "TENANT_DAILY_BUDGET_USD"
        ]

    _put(payload, "sandbox", "provider", gradellm.get("SANDBOX_PROVIDER"))
    _put(payload, "sandbox", "timeout_s", gradellm.get("SANDBOX_TIMEOUT_S"))
    memory = _memory_mb(gradellm.get("SANDBOX_MEMORY_LIMIT"))
    _put(payload, "sandbox", "memory_mb", memory)
    _put(payload, "sandbox", "cpus", _float_or_none(gradellm.get("SANDBOX_CPU_LIMIT")))

    _put(payload, "policy", "auto_release", gradellm.get("AUTO_RELEASE_GRADES"))

    return payload


def _float_or_none(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _memory_mb(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip().lower()
    multiplier = 1
    if text.endswith("g"):
        multiplier, text = 1024, text[:-1]
    elif text.endswith("m"):
        multiplier, text = 1, text[:-1]
    elif text.endswith("k"):
        return max(1, int(float(text[:-1]) / 1024)) if text[:-1] else None
    try:
        return int(float(text) * multiplier)
    except ValueError:
        return None


def deployment_config() -> GradeLLMConfig:
    return GradeLLMConfig.model_validate(deployment_defaults())
