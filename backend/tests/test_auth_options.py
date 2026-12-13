from __future__ import annotations

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.test import override_settings
from django.urls import path
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from gradellm.tenancy.models import Membership, PlatformAccess, Role, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db

urlpatterns = [path("admin/", admin.site.urls)]
OPTIONS = "/api/auth/options/"
PASSWORD = "correct-horse-battery-staple-42"
SIGNUP = {"email": "marker@example.edu", "password": PASSWORD, "organisation": "College"}


@pytest.fixture
def api(settings):
    cache.clear()
    for name in PlatformAccess.OPTIONS:
        setattr(settings, f"GRADELLM_ALLOW_{name.upper()}", True)
    PlatformAccess.objects.get_or_create(pk=1)
    return APIClient()


def test_public_options_are_effective_booleans_only(api, settings):
    response = api.get(OPTIONS, HTTP_AUTHORIZATION="Bearer invalid", HTTP_X_TENANT="unknown")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json() == {
        "registration": True,
        "password_login": True,
        "password_reset": True,
        "key_login": True,
    }
    settings.GRADELLM_ALLOW_REGISTRATION = False
    assert api.get(OPTIONS).json()["registration"] is False
    assert api.post(OPTIONS, {"registration": True}, format="json").status_code == 405
    assert api.post("/api/auth/signup/", SIGNUP, format="json").status_code == 403
    assert not get_user_model().objects.filter(email=SIGNUP["email"]).exists()
    assert not Tenant.objects.filter(name="College").exists()


def test_disabled_password_login_closes_all_token_issuers_but_preserves_access(api, settings):
    user = get_user_model().objects.create_user(username="alice", password=PASSWORD)
    refresh = RefreshToken.for_user(user)
    access = str(refresh.access_token)
    settings.GRADELLM_ALLOW_PASSWORD_LOGIN = False
    PlatformAccess.objects.update(registration=True, password_reset=True)
    assert api.get(OPTIONS).json() == {
        "registration": False,
        "password_login": False,
        "password_reset": False,
        "key_login": True,
    }
    for endpoint, payload in (
        ("token", {"username": user.username, "password": PASSWORD}),
        ("token/refresh", {"refresh": str(refresh)}),
        ("signup", SIGNUP),
        ("password/reset", {"email": "alice@example.edu"}),
        ("password/reset/confirm", {}),
    ):
        response = api.post(f"/api/auth/{endpoint}/", payload, format="json")
        assert response.status_code == 403
        assert set(response.json()) == {"detail"}
    assert not Tenant.objects.filter(name="College").exists()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert api.post("/api/auth/password/change/", {}, format="json").status_code == 403
    assert api.get("/api/v1/me/").json()["name"] == user.username


def test_disabling_reset_also_blocks_previously_issued_links(api, settings, mailoutbox):
    user = get_user_model().objects.create_user(
        username="alice", email="alice@example.edu", password=PASSWORD
    )
    reset = {
        "uid": urlsafe_base64_encode(force_bytes(user.pk)),
        "token": default_token_generator.make_token(user),
        "password": "new-password-that-is-long-enough-98",
    }
    settings.GRADELLM_ALLOW_PASSWORD_RESET = False
    assert api.get(OPTIONS).json()["password_reset"] is False
    endpoint = "/api/auth/password/reset/"
    assert api.post(endpoint, {"email": user.email}, format="json").status_code == 403
    assert not mailoutbox
    assert api.post(endpoint + "confirm/", reset, format="json").status_code == 403
    response = api.post(
        "/api/auth/token/", {"username": user.username, "password": PASSWORD}, format="json"
    )
    assert response.status_code == 200


def test_key_login_only_controls_the_console_option(api, tenant, settings):
    settings.GRADELLM_ALLOW_KEY_LOGIN = False
    assert api.get(OPTIONS).json()["key_login"] is False
    _, key = issue_api_key(tenant=tenant, name="integration", scopes=["run.read"])
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    assert api.get("/api/v1/me/").json()["kind"] == "service_account"
    assert api.get("/api/v1/runs/").status_code == 200


@override_settings(ROOT_URLCONF=__name__)
def test_platform_admin_permission_required_to_manage_and_restore_defaults(
    api, settings, tenant
):
    settings.GRADELLM_ALLOW_PASSWORD_LOGIN = False
    settings.GRADELLM_ALLOW_KEY_LOGIN = False
    url = "/admin/tenancy/platformaccess/1/change/"
    owner = get_user_model().objects.create_user(username="owner", is_staff=True)
    Membership.objects.create(user=owner, tenant=tenant, role=Role.OWNER)
    owner.user_permissions.add(Permission.objects.get(codename="view_platformaccess"))
    api.force_login(owner)
    assert api.get(url).status_code == 403
    assert api.post(url, {"password_login": "true"}).status_code == 403
    assert not PlatformAccess.options()["password_login"]
    api.logout()

    operator = get_user_model().objects.create_user(username="operator", is_staff=True)
    operator.user_permissions.add(Permission.objects.get(codename="change_platformaccess"))
    api.force_login(operator)
    assert api.get(url).status_code == 200
    assert api.post(url, {"registration": "false"}).status_code == 302
    assert PlatformAccess.objects.get(pk=1).registration is False
    assert not operator.has_perm("auth.change_user")
    api.logout()

    get_user_model().objects.create_superuser(username="platform", password=PASSWORD)
    response = api.post("/admin/login/", {"username": "platform", "password": PASSWORD})
    assert response.status_code == 302
    page = api.get(url)
    assert page.status_code == 200
    assert b"Inherit deployment default (disabled)" in page.content
    choices = {
        "registration": "false",
        "password_login": "true",
        "password_reset": "unknown",
        "key_login": "true",
    }
    assert api.post(url, choices).status_code == 302
    assert PlatformAccess.options() == {
        "registration": False,
        "password_login": True,
        "password_reset": True,
        "key_login": True,
    }
    assert api.post(url, dict.fromkeys(choices, "unknown")).status_code == 302
    assert not any(PlatformAccess.options().values())
    assert api.get(url).status_code == 200
