from __future__ import annotations

from django.apps import AppConfig


class ScoringConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.scoring"
    label = "scoring"
    verbose_name = "Scoring & calibration"
