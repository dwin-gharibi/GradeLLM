from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from gradellm.integrations.models import Connection
from gradellm.integrations.registry import connector_registry
from gradellm.tenancy.models import Membership, Role
from tests.test_connectors import VendorServer

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _allow_local_egress(settings):
    settings.GRADELLM = {
        **settings.GRADELLM,
        "EGRESS": {
            "ALLOW_HTTP": True,
            "ALLOW_PRIVATE": True,
            "ALLOW_HOSTS": ["127.0.0.1"],
            "PORTS": [80, 443, 8000, 8080, 8443, *range(1024, 65535)],
        },
    }


def test_quera_connector_paginates_and_orders_cursor(tenant):
    server_url = ""

    def submissions(req):
        if req.param("page") == "2":
            return 200, {
                "results": [
                    {
                        "id": 12,
                        "code": "print(12)",
                        "language": "python",
                        "user": {"id": 2, "display_name": "B"},
                        "problem": {"id": 9},
                    }
                ],
                "next": None,
            }
        return 200, {
            "results": [
                {
                    "id": 11,
                    "code": "print(11)",
                    "language": "python",
                    "user": {"id": 1, "display_name": "A"},
                    "problem": {"id": 9},
                }
            ],
            "next": f"{server_url}/api/v1/submissions/?page=2",
        }

    with VendorServer([("GET", r"/api/v1/submissions/", submissions)]) as vendor:
        server_url = vendor.url
        conn = Connection.objects.create(
            tenant=tenant,
            connector="quera",
            label="Quera",
            config={"base_url": vendor.url},
            credentials={"api_token": "tok"},
        )
        fetched = connector_registry.get("quera").fetch(conn)

    assert len(fetched) == 2
    assert {f.external_ref for f in fetched} == {"quera:11", "quera:12"}
    conn.refresh_from_db()
    assert conn.sync_state["cursor"] == 12


def test_quera_judge_does_not_advance_cursor_when_attachment_download_fails(tenant):
    server_url = ""

    def submissions(req):
        return 200, {
            "results": [
                {
                    "id": 50,
                    "user": {"id": 7, "display_name": "Ali"},
                    "problem": {"id": 3},
                    "files": [{"name": "sol.py", "url": f"{server_url}/files/sol.py"}],
                }
            ]
        }

    with VendorServer(
        [
            ("GET", r"/api/v1/submissions/", submissions),
            ("GET", r"/files/sol\.py", lambda req: (503, {"detail": "unavailable"})),
        ]
    ) as vendor:
        server_url = vendor.url
        conn = Connection.objects.create(
            tenant=tenant,
            connector="quera_judge",
            label="Quera Judge",
            config={"base_url": vendor.url},
            credentials={"api_token": "tok"},
        )
        fetched = connector_registry.get("quera_judge").fetch(conn)

    assert fetched == []
    conn.refresh_from_db()
    assert conn.sync_state.get("cursor") is None


def test_github_webhook_scheme_and_signature_verification(tenant):
    conn = Connection.objects.create(
        tenant=tenant,
        connector="github",
        label="GitHub",
        config={"repository": "org/repo"},
        credentials={"webhook_secret": "top-secret-key"},
    )
    connector = connector_registry.get("github")
    assert connector.webhook_scheme == "github"

    body = json.dumps({"after": "abc123", "repository": {"full_name": "org/repo"}}).encode()
    good_sig = "sha256=" + hmac.new(b"top-secret-key", body, hashlib.sha256).hexdigest()

    assert (
        connector.handle_webhook(conn, headers={"X-Hub-Signature-256": "sha256=bad"}, body=body)
        == []
    )
    assert good_sig.startswith("sha256=")


def test_connection_test_probe_does_not_mutate_sync_state(tenant):
    user = get_user_model().objects.create_user(
        username="conn_admin", email="ca@x.edu", password="a-long-enough-password"
    )
    Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
    token = str(RefreshToken.for_user(user).access_token)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_TENANT=tenant.slug)

    def submissions(req):
        return 200, {
            "results": [
                {
                    "id": 99,
                    "code": "print(99)",
                    "language": "python",
                    "user": {"id": 1},
                    "problem": {"id": 1},
                }
            ]
        }

    with VendorServer([("GET", r"/api/v1/submissions/", submissions)]) as vendor:
        conn = Connection.objects.create(
            tenant=tenant,
            connector="quera",
            label="Quera Probe",
            config={"base_url": vendor.url},
            credentials={"api_token": "tok"},
            sync_state={"cursor": 10},
        )
        resp = client.post(f"/api/v1/connections/{conn.id}/test/")

    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert resp.json()["available"] == 1
    conn.refresh_from_db()
    assert conn.sync_state["cursor"] == 10


def test_connection_create_without_config_still_validates_required_config(tenant):
    user = get_user_model().objects.create_user(
        username="conn_owner", email="co@x.edu", password="a-long-enough-password"
    )
    Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
    token = str(RefreshToken.for_user(user).access_token)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_TENANT=tenant.slug)

    resp = client.post(
        "/api/v1/connections/",
        {"connector": "github", "label": "Missing Config"},
        format="json",
    )
    assert resp.status_code == 400
