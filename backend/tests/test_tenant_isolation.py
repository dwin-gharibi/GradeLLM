from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from gradellm.submissions.models import Assignment
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


def _user(name: str):
    return get_user_model().objects.create_user(
        username=name, email=f"{name}@example.edu", password="a-long-enough-password"
    )


def test_mixed_session_and_jwt_cannot_leak_session_tenant():
    tenant_a = Tenant.objects.create(slug="tenant-a", name="Tenant A")
    tenant_b = Tenant.objects.create(slug="tenant-b", name="Tenant B")
    user_a = _user("user_a")
    user_b = _user("user_b")
    Membership.objects.create(tenant=tenant_a, user=user_a, role=Role.OWNER)
    Membership.objects.create(tenant=tenant_b, user=user_b, role=Role.STUDENT)

    client = APIClient()
    client.force_login(user_a)
    token_b = str(RefreshToken.for_user(user_b).access_token)

    response = client.get(
        "/api/v1/assignments/",
        HTTP_AUTHORIZATION=f"Bearer {token_b}",
        HTTP_X_TENANT="tenant-a",
    )
    assert response.status_code in (401, 403)


def test_mixed_session_and_api_key_uses_api_key_tenant():
    tenant_a = Tenant.objects.create(slug="tenant-a-key", name="Tenant A Key")
    tenant_b = Tenant.objects.create(slug="tenant-b-key", name="Tenant B Key")
    user_a = _user("user_ak")
    Membership.objects.create(tenant=tenant_a, user=user_a, role=Role.OWNER)
    _, raw_key = issue_api_key(tenant=tenant_b, name="svc-b", scopes=["rubric.read"])

    client = APIClient()
    client.force_login(user_a)

    resp = client.post(
        "/api/v1/assignments/",
        {"slug": "pwn", "title": "Pwned"},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {raw_key}",
    )
    assert resp.status_code == 403
    assert Assignment.objects.filter(tenant=tenant_a).count() == 0


def test_inactive_tenant_is_rejected_for_jwt_and_api_key():
    tenant = Tenant.objects.create(slug="disabled-org", name="Disabled", is_active=False)
    user = _user("disabled_owner")
    Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
    _, raw_key = issue_api_key(tenant=tenant, name="disabled-key", scopes=["*"])

    jwt_client = APIClient()
    token = str(RefreshToken.for_user(user).access_token)
    r1 = jwt_client.get(
        "/api/v1/assignments/",
        HTTP_AUTHORIZATION=f"Bearer {token}",
        HTTP_X_TENANT="disabled-org",
    )
    assert r1.status_code == 403

    key_client = APIClient()
    r2 = key_client.get(
        "/api/v1/assignments/",
        HTTP_AUTHORIZATION=f"Bearer {raw_key}",
    )
    assert r2.status_code in (401, 403)
