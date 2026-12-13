from __future__ import annotations

from django.apps import AppConfig


class BoardsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.boards"
    label = "boards"
    verbose_name = "Scoreboards & participant dashboards"
