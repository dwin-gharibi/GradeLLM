from __future__ import annotations

from django.utils import timezone
from rest_framework import authentication, exceptions

from gradellm.tenancy.services import resolve_api_key

HEADER = "HTTP_AUTHORIZATION"
SCHEME = "Bearer"


class ServiceAccount:
    is_authenticated = True
    is_anonymous = False
    is_active = True
    is_staff = False
    is_superuser = False

    def __init__(self, api_key) -> None:
        self.api_key = api_key
        self.tenant = api_key.tenant
        self.pk = None
        self.username = f"service:{api_key.name}"

    def __str__(self) -> str:
        return self.username

    def has_permission(self, permission: str) -> bool:
        scopes = self.api_key.scopes or []
        return "*" in scopes or permission in scopes


class ApiKeyAuthentication(authentication.BaseAuthentication):
    keyword = SCHEME

    def authenticate(self, request):
        header = request.META.get(HEADER, "")
        if not header.startswith(f"{self.keyword} "):
            return None

        raw = header[len(self.keyword) + 1 :].strip()
        if not raw.startswith("glm_"):
            return None

        api_key = resolve_api_key(raw)
        if api_key is None:
            raise exceptions.AuthenticationFailed("Invalid or revoked API key.")
        if not api_key.is_active:
            raise exceptions.AuthenticationFailed("This API key has expired.")

        try:
            type(api_key).objects.filter(pk=api_key.pk).update(last_used_at=timezone.now())
        except Exception:  # pragma: no cover
            pass

        request.api_key = api_key
        return ServiceAccount(api_key), api_key

    def authenticate_header(self, request) -> str:
        return self.keyword
