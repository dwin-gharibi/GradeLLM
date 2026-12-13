from __future__ import annotations

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from gradellm.tenancy.onboarding import (
    AuthOptionsView,
    ChangePasswordView,
    PasswordResetConfirmView,
    PasswordResetRequestView,
    SignUpView,
    ThrottledTokenObtainPairView,
    ThrottledTokenRefreshView,
)

urlpatterns = [
    path("api/v1/", include("gradellm.api.urls")),
    path("api/v1/exports/", include("gradellm.exports.urls")),
    path("api/v1/configuration/", include("gradellm.configuration.urls")),
    path("api/auth/options/", AuthOptionsView.as_view(), name="auth-options"),
    path(
        "api/auth/token/",
        ThrottledTokenObtainPairView.as_view(),
        name="token-obtain",
    ),
    path(
        "api/auth/token/refresh/",
        ThrottledTokenRefreshView.as_view(),
        name="token-refresh",
    ),
    path("api/auth/signup/", SignUpView.as_view(), name="signup"),
    path(
        "api/auth/password/reset/",
        PasswordResetRequestView.as_view(),
        name="password-reset",
    ),
    path(
        "api/auth/password/reset/confirm/",
        PasswordResetConfirmView.as_view(),
        name="password-reset-confirm",
    ),
    path("api/auth/password/change/", ChangePasswordView.as_view(), name="password-change"),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

if getattr(settings, "ADMIN_ENABLED", settings.DEBUG):
    urlpatterns.insert(0, path("admin/", admin.site.urls))

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
