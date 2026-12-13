from __future__ import annotations

from django.urls import path

from gradellm.notifications import views

app_name = "notifications"

urlpatterns = [
    path("", views.NotificationListView.as_view(), name="notification-list"),
    path("summary/", views.SummaryView.as_view(), name="notification-summary"),
    path("read-all/", views.MarkAllReadView.as_view(), name="notification-read-all"),
    path("preferences/", views.PreferencesView.as_view(), name="notification-preferences"),
    path(
        "<uuid:notification_id>/read/",
        views.MarkReadView.as_view(),
        name="notification-read",
    ),
]
