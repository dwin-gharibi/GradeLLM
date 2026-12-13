from __future__ import annotations

from django.apps import AppConfig


class RulesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.rules"
    label = "rules"
    verbose_name = "Rule engine"
