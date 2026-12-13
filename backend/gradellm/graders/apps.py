from __future__ import annotations

from django.apps import AppConfig


class GradersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.graders"
    verbose_name = "Grader profiles"
