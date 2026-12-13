from __future__ import annotations

from django.apps import AppConfig


class IntegrityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.integrity"
    label = "integrity"
    verbose_name = "Integrity & review flags"
