from __future__ import annotations

import importlib
from importlib.metadata import entry_points

import structlog
from django.apps import apps

logger = structlog.get_logger(__name__)

ENTRY_POINT_GROUP = "gradellm.plugins"
BUILTIN_MODULES = ("builtin",)

CORE_PLUGIN_PACKAGES = (
    "gradellm.sandbox",
    "gradellm.tools",
    "gradellm.workers",
    "gradellm.gateway",
    "gradellm.judges",
    "gradellm.media",
    "gradellm.agents",
    "gradellm.guardrails",
    "gradellm.observability",
)

_loaded = False


def load_plugins(*, force: bool = False) -> list[str]:
    global _loaded
    if _loaded and not force:
        return []

    loaded: list[str] = []
    loaded.extend(_load_builtin_modules())
    loaded.extend(_load_entry_points())
    _loaded = True
    logger.info("plugins.loaded", count=len(loaded), modules=loaded)
    return loaded


def _plugin_packages() -> list[str]:
    packages = [
        app_config.name
        for app_config in apps.get_app_configs()
        if app_config.name.startswith("gradellm.")
    ]
    packages.extend(CORE_PLUGIN_PACKAGES)
    return list(dict.fromkeys(packages))


def _load_builtin_modules() -> list[str]:
    loaded: list[str] = []
    for package in _plugin_packages():
        for suffix in BUILTIN_MODULES:
            dotted = f"{package}.{suffix}"
            try:
                importlib.import_module(dotted)
            except ModuleNotFoundError as exc:
                if exc.name != dotted:
                    raise
                continue
            loaded.append(dotted)
    return loaded


def _load_entry_points() -> list[str]:
    loaded: list[str] = []
    try:
        discovered = entry_points(group=ENTRY_POINT_GROUP)
    except TypeError:  # pragma: no cover
        discovered = entry_points().get(ENTRY_POINT_GROUP, [])  # type: ignore[attr-defined]

    for entry_point in discovered:
        try:
            plugin = entry_point.load()
        except Exception:
            logger.exception("plugins.entry_point_failed", entry_point=entry_point.name)
            continue
        setup = getattr(plugin, "setup", None)
        if callable(setup):
            try:
                setup()
            except Exception:
                logger.exception("plugins.setup_failed", entry_point=entry_point.name)
                continue
        loaded.append(entry_point.name)
    return loaded
