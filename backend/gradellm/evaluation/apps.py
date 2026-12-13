from __future__ import annotations

from django.apps import AppConfig


class EvaluationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.evaluation"
    label = "evaluation"
    verbose_name = "Evaluation runs"
