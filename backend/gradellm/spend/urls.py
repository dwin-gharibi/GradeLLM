from __future__ import annotations

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from gradellm.spend import views

app_name = "spend"

router = DefaultRouter()
router.register("keys", views.VirtualKeyViewSet, basename="virtual-key")

urlpatterns = [
    path("summary/", views.SpendSummaryView.as_view(), name="spend-summary"),
    path("ledger/", views.SpendLedgerView.as_view(), name="spend-ledger"),
    path("forecast/", views.SpendForecastView.as_view(), name="spend-forecast"),
    path("model-groups/", views.ModelGroupView.as_view(), name="spend-model-groups"),
    path("", include(router.urls)),
]
