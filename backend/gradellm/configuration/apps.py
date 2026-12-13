from __future__ import annotations

from django.apps import AppConfig


class ConfigurationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.configuration"
    label = "configuration"
    verbose_name = "Configuration and governance"
