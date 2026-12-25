from __future__ import annotations

from django.conf import settings

BUILTIN_GROUPS: dict[str, str] = {
    "litellm": "litellm",
    "litellm-text": "litellm",
    "claude": "anthropic",
    "claude-fast": "anthropic",
    "claude-deep": "anthropic",
    "claude-agentic": "anthropic-agentic",
    "claude-agentic-fast": "anthropic-agentic",
    "openrouter": "openrouter",
    "or-qwen": "openrouter",
    "or-gemini": "openrouter",
    "or-liquid-free": "openrouter-free",
    "or-ling-free": "openrouter-free",
    "or-nemotron-free": "openrouter-free",
    "or-nemotron-super-free": "openrouter-free",
    "or-gemma-free": "openrouter-free",
    "or-flint-free": "openrouter-free",
    "or-glm-free": "openrouter-free",
    "heuristic": "local",
}

UNATTRIBUTED = "unattributed"


def _overrides() -> dict[str, str]:
    configured = settings.GRADELLM.get("JUDGE_MODEL_GROUPS") or {}
    if not isinstance(configured, dict):
        return {}
    return {
        str(judge): group
        for judge, group in configured.items()
        if isinstance(group, str) and group.strip()
    }


def model_group_for(judge_name: str) -> str:
    name = (judge_name or "").strip()
    if not name:
        return UNATTRIBUTED
    return _overrides().get(name) or BUILTIN_GROUPS.get(name) or name


def known_groups() -> list[str]:
    from gradellm.judges.base import judge_registry

    groups = set(BUILTIN_GROUPS.values()) | set(_overrides().values())
    groups.update(model_group_for(name) for name in judge_registry.names())
    return sorted(groups)


def judges_in(group: str) -> list[str]:
    from gradellm.judges.base import judge_registry

    return sorted(name for name in judge_registry.names() if model_group_for(name) == group)
