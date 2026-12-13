from __future__ import annotations

from importlib import import_module

import structlog

logger = structlog.get_logger(__name__)

PROVIDER_MODULES = ("telegram", "quera", "juniora", "lms", "sinks")


def register_all() -> list[str]:
    loaded = []
    for name in PROVIDER_MODULES:
        import_module(f"{__name__}.{name}")
        loaded.append(f"{__name__}.{name}")

    import_module("gradellm.integrations.webhooks")
    loaded.append("gradellm.integrations.webhooks")

    logger.debug("integrations.providers_loaded", modules=loaded)
    return loaded


__all__ = ["PROVIDER_MODULES", "register_all"]
