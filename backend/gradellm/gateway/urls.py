from __future__ import annotations

from django.urls import path

from gradellm.gateway import views

app_name = "gateway"

urlpatterns = [
    path("health/", views.GatewayHealthView.as_view(), name="gateway-health"),
]
