from __future__ import annotations

from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.core"
    label = "core"
    verbose_name = "Core"

    def ready(self) -> None:
        from django.conf import settings

        from gradellm.observability.logging import configure as configure_logging

        configure_logging(
            json_logs=settings.GRADELLM.get("JSON_LOGS"),
            level=settings.GRADELLM.get("LOG_LEVEL"),
        )

        from gradellm.core.plugins import load_plugins

        load_plugins()
