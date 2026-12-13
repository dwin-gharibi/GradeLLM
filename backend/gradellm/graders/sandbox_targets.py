from __future__ import annotations

import json
import os
import re
from dataclasses import replace


def resolve_driver(provider: str, target: str, workspace: str) -> str:
    if not workspace:
        return ""
    if (provider, target) == ("docker", "docker"):
        return "docker"
    try:
        targets = json.loads(os.getenv("GRADELLM_AGENT_SANDBOX_TARGETS", "{}"))
    except (ValueError, RecursionError):
        return ""
    entry = targets.get(target) if isinstance(targets, dict) else None
    if not isinstance(entry, dict) or entry.get("provider") != provider:
        return ""
    tenants = entry.get("tenants")
    if not isinstance(tenants, list) or workspace not in tenants:
        return ""
    driver = entry.get("driver")
    if not isinstance(driver, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", driver):
        return ""
    if driver in {"none", "disabled", "local", "subprocess", "docker"}:
        return ""
    return driver


def bounded_limits(profile, ceiling):
    return replace(
        ceiling,
        timeout_s=min(ceiling.timeout_s, profile.timeout_s),
        cpus=min(ceiling.cpus, profile.cpus),
        memory_mb=min(ceiling.memory_mb, profile.memory_mb),
        max_commands=min(ceiling.max_commands, profile.max_commands),
        network=False,
    )
