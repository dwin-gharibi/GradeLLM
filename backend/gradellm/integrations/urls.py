from __future__ import annotations

from django.urls import path

from gradellm.integrations.webhooks.views import receive_webhook

app_name = "integrations"

urlpatterns = [
    path("<uuid:connection_id>/", receive_webhook, name="integration-webhook"),
]
