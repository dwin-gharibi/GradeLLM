from __future__ import annotations

from django.urls import path

from gradellm.exports import transfer, views

FORMAT_PATTERN = "<str:format_name>"


def register(router, *, prefix: str = "export-jobs") -> None:
    router.register(prefix, views.ExportJobViewSet, basename="export-job")


urlpatterns = [
    path(
        "transfer/<str:dataset>/", transfer.TransferImportView.as_view(), name="transfer-import"
    ),
    path(
        f"transfer/<str:dataset>/{FORMAT_PATTERN}/",
        transfer.TransferExportView.as_view(),
        name="transfer-export",
    ),
    path("formats/", views.ExportFormatsView.as_view(), name="export-formats"),
    path(
        f"runs/<uuid:run_id>/{FORMAT_PATTERN}/",
        views.RunExportView.as_view(),
        name="export-run",
    ),
    path(
        f"assignments/<uuid:assignment_id>/{FORMAT_PATTERN}/",
        views.AssignmentExportView.as_view(),
        name="export-assignment",
    ),
    path(
        "download/<str:token>/",
        views.ExportDownloadView.as_view(),
        name="export-download",
    ),
]
