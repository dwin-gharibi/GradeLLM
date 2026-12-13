from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.webhooks.models import WebhookDelivery
from gradellm.tenancy.models import Membership, Role, Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client(tenant):
    user = get_user_model().objects.create_user(
        username="integrations-reader", password="test-password"
    )
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def other_tenant(db):
    return Tenant.objects.create(slug="other-uni", name="Other University")


@pytest.fixture
def connection(tenant):
    return Connection.objects.create(
        tenant=tenant,
        connector="telegram_bot",
        label="main",
        config={"chat_id": "4242"},
        credentials={"bot_token": "123456:SECRET-TOKEN-VALUE"},
    )


def _delivery(connection, status, **extra):
    return WebhookDelivery.objects.create(
        tenant=connection.tenant,
        connection=connection,
        connector=connection.connector,
        idempotency_key=f"key-{timezone.now().timestamp()}-{status}-{extra.get('n', 0)}",
        status=status,
        **{k: v for k, v in extra.items() if k != "n"},
    )


def test_credentials_never_reach_the_response(api_client, connection):
    response = api_client.get("/api/v1/connections/")
    assert response.status_code == 200

    body = response.content.decode()
    assert "SECRET-TOKEN-VALUE" not in body
    assert "4242" in body


def test_the_response_names_which_credentials_are_set(api_client, connection):
    row = api_client.get("/api/v1/connections/").json()["results"][0]

    assert row["credential_keys"] == ["bot_token"]
    assert "SECRET-TOKEN-VALUE" not in str(row)


def test_the_health_counters_count_the_right_things(api_client, connection):
    SyncLog.objects.create(
        tenant=connection.tenant, connection=connection, direction="inbound", succeeded=True
    )
    SyncLog.objects.create(
        tenant=connection.tenant, connection=connection, direction="inbound", succeeded=True
    )
    SyncLog.objects.create(
        tenant=connection.tenant, connection=connection, direction="inbound", succeeded=False
    )
    _delivery(connection, WebhookDelivery.Status.ACCEPTED, n=1)
    _delivery(connection, WebhookDelivery.Status.REJECTED, n=2)
    _delivery(connection, WebhookDelivery.Status.FAILED, n=3)

    row = api_client.get("/api/v1/connections/").json()["results"][0]
    health = row["health"]

    assert health["syncs_ok"] == 2
    assert health["syncs_failed"] == 1
    assert health["deliveries_accepted"] == 1
    assert health["deliveries_refused"] == 2


def test_the_counters_do_not_multiply_each_other(api_client, connection):
    for _ in range(3):
        SyncLog.objects.create(
            tenant=connection.tenant,
            connection=connection,
            direction="inbound",
            succeeded=True,
        )
    for index in range(3):
        _delivery(connection, WebhookDelivery.Status.ACCEPTED, n=index)

    health = api_client.get("/api/v1/connections/").json()["results"][0]["health"]
    assert health["syncs_ok"] == 3
    assert health["deliveries_accepted"] == 3


def test_the_webhook_path_is_the_one_that_is_actually_mounted(api_client, connection):
    row = api_client.get("/api/v1/connections/").json()["results"][0]
    assert row["webhook_path"] == f"/api/v1/webhooks/{connection.id}/"


def test_activity_returns_both_halves_of_the_story(api_client, connection):
    SyncLog.objects.create(
        tenant=connection.tenant,
        connection=connection,
        direction="inbound",
        succeeded=False,
        detail="the poller could not authenticate",
    )
    _delivery(connection, WebhookDelivery.Status.REJECTED, reason="bad signature", n=9)

    body = api_client.get(f"/api/v1/connections/{connection.id}/activity/").json()
    assert body["syncs"][0]["detail"] == "the poller could not authenticate"
    assert body["deliveries"][0]["reason"] == "bad signature"


def test_another_tenants_connection_is_not_found(api_client, other_tenant):
    theirs = Connection.objects.create(
        tenant=other_tenant, connector="telegram_bot", label="theirs"
    )
    assert api_client.get(f"/api/v1/connections/{theirs.id}/").status_code == 404
    assert api_client.get(f"/api/v1/connections/{theirs.id}/activity/").status_code == 404


def test_search_and_paging_are_scoped_to_current_tenant(
    api_client, tenant, other_tenant, connection
):
    Connection.objects.create(tenant=other_tenant, connector="telegram_bot", label="main")
    Connection.objects.create(tenant=tenant, connector="gotify", label="Main office")
    path = "/api/v1/connections/?search=MAIN&page_size=1"
    first = api_client.get(path).json()
    assert first["count"] == 2 and first["next"]
    assert first["results"][0]["label"] == "Main office"
    second = api_client.get(path + "&page=2").json()
    assert second["results"][0]["id"] == str(connection.id)
    assert not second["next"] and second["previous"]
    assert api_client.get("/api/v1/connections/?search=teleGram").json()["count"] == 1
    assert api_client.get("/api/v1/connections/?search=SECRET-TOKEN").json()["count"] == 0


def test_state_filters_cover_all_pages_and_respect_workspace_and_search(
    api_client, tenant, other_tenant, connection
):
    paused = Connection.objects.create(
        tenant=tenant, connector="gotify", label="Muted", is_active=False
    )
    other = Connection.objects.create(tenant=other_tenant, connector="gotify", label="Other")
    _delivery(other, WebhookDelivery.Status.REJECTED)
    _delivery(paused, WebhookDelivery.Status.REJECTED)
    SyncLog.objects.create(
        tenant=tenant, connection=connection, direction="inbound", succeeded=False
    )
    path = "/api/v1/connections/?page_size=1&state="
    assert api_client.get(path + "active").json()["results"][0]["id"] == str(connection.id)
    assert api_client.get(path + "paused").json()["results"][0]["id"] == str(paused.id)
    failing = api_client.get(path + "failing").json()
    assert failing["count"] == 2 and failing["next"]
    assert api_client.get(path + "failing&search=main").json()["count"] == 1
    assert api_client.get(path + "paused&search=main").json()["count"] == 0
