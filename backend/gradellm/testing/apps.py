from __future__ import annotations

from django.apps import AppConfig


class TestingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.testing"
    label = "gradellm_testing"
    verbose_name = "Instructor-defined tests"
