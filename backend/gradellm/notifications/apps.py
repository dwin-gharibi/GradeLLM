from __future__ import annotations

from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "gradellm.notifications"
    label = "notifications"
    verbose_name = "Notifications"

    def ready(self) -> None:
        from gradellm.notifications import signals

        signals.connect()
