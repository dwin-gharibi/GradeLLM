from __future__ import annotations

from django.urls import path

from gradellm.configuration import views

app_name = "configuration"

urlpatterns = [
    path("config/", views.ConfigurationView.as_view(), name="config"),
    path("config/validate/", views.ValidateView.as_view(), name="config-validate"),
    path("config/history/", views.HistoryView.as_view(), name="config-history"),
    path("config/versions/<int:version>/", views.VersionView.as_view(), name="config-version"),
    path("config/diff/", views.DiffView.as_view(), name="config-diff"),
    path("config/rollback/", views.RollbackView.as_view(), name="config-rollback"),
    path("config/export/", views.ExportView.as_view(), name="config-export"),
    path("config/import/", views.ImportView.as_view(), name="config-import"),
    path(
        "config/assignments/<slug:slug>/",
        views.AssignmentOverrideView.as_view(),
        name="config-assignment",
    ),
    path("flags/", views.FlagsView.as_view(), name="flags"),
    path("flags/<str:key>/", views.FlagView.as_view(), name="flag"),
    path(
        "rubrics/<uuid:rubric_id>/validate/",
        views.RubricValidateView.as_view(),
        name="rubric-validate",
    ),
    path(
        "rubrics/validate/",
        views.RubricDocumentValidateView.as_view(),
        name="rubric-document-validate",
    ),
    path(
        "rubrics/<uuid:rubric_id>/dry-run/",
        views.RubricDryRunView.as_view(),
        name="rubric-dry-run",
    ),
    path("policy/preview/", views.PolicyPreviewView.as_view(), name="policy-preview"),
    path("retention/", views.RetentionView.as_view(), name="retention"),
]
