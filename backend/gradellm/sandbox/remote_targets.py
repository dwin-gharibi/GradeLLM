from __future__ import annotations

import json
import os
import re
from collections import Counter

import structlog

from gradellm.sandbox.base import sandbox_registry
from gradellm.sandbox.opensandbox import OpenSandbox

logger = structlog.get_logger(__name__)
DRIVERS = "GRADELLM_OPENSANDBOX_DRIVERS"
TARGETS = "GRADELLM_AGENT_SANDBOX_TARGETS"
_PROVIDERS = ("kubernetes", "vm", "opensandbox", "cubesandbox", "custom")
_RESERVED = {"disabled", "none", "local", "subprocess", "docker", "opensandbox", "kubernetes"}
_SLUG = re.compile(r"[a-zA-Z0-9_-]{1,64}")
_SECRET_REF = re.compile(r"GRADELLM_OPENSANDBOX_KEY_[A-Z0-9_]{1,64}")


class _ProfileDriver(OpenSandbox):
    profile_only = True


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate sandbox configuration field")
    return result


def _mapping(variable: str) -> dict:
    try:
        value = json.loads(os.getenv(variable) or "{}", object_pairs_hook=_unique_object)
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    logger.warning("sandbox.invalid_operator_mapping", variable=variable)
    return {}


def is_profile_driver(name: str) -> bool:
    return getattr(sandbox_registry.try_get(name), "profile_only", False) is True


def allows_workspace(driver: str, workspace: str) -> bool:
    if not is_profile_driver(driver):
        return True
    if not workspace or not _SLUG.fullmatch(workspace):
        return False
    for target, entry in _mapping(TARGETS).items():
        if not _SLUG.fullmatch(target) or not isinstance(entry, dict):
            continue
        if entry.get("driver") != driver or entry.get("provider") not in _PROVIDERS:
            continue
        tenants = entry.get("tenants")
        if isinstance(tenants, list) and workspace in tenants:
            return True
    return False


def install_remote_targets() -> None:
    configs = _mapping(DRIVERS)
    references = Counter(
        spec["api_key_env"]
        for spec in configs.values()
        if isinstance(spec, dict) and isinstance(spec.get("api_key_env"), str)
    )
    for name, spec in configs.items():
        if (
            not _SLUG.fullmatch(name)
            or name.lower() in _RESERVED
            or name in sandbox_registry
            or name == os.getenv("GRADELLM_SANDBOX_PROVIDER")
            or not isinstance(spec, dict)
            or set(spec) != {"url", "api_key_env", "image"}
            or not all(isinstance(value, str) for value in spec.values())
            or not _SECRET_REF.fullmatch(spec["api_key_env"])
            or references[spec["api_key_env"]] != 1
        ):
            logger.warning("sandbox.invalid_remote_driver")
            continue
        driver = _ProfileDriver(
            name=name,
            origin=spec["url"],
            api_key=os.getenv(spec["api_key_env"], ""),
            image=spec["image"],
        )
        if not driver.is_available():
            logger.warning("sandbox.unconfigured_remote_driver", driver=name)
            continue
        sandbox_registry.register(name, driver, version=driver.version)
