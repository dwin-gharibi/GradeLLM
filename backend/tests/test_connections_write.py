from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.integrations.models import Connection
from gradellm.tenancy.models import AuditLog, Membership, Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture(autouse=True)
def resolvable(monkeypatch):
    import socket

    def fake(host, port, *args, **kwargs):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("93.184.216.34", port),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake)


def _member(tenant, role, username):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


@pytest.fixture
def admin(api, tenant):
    user = _member(tenant, Role.ADMIN, "connection-admin")
    api.force_authenticate(user=user)
    api.credentials(HTTP_X_TENANT=tenant.slug)
    return user


@pytest.fixture
def webhook_body():
    return {
        "connector": "webhook",
        "label": "Course pushes",
        "config": {"url": "https://lms.example.test/gradellm"},
        "credentials": {"signing_secret": "s3cret-signing-key"},
        "subscribed_events": ["run.completed"],
    }


def test_an_admin_can_create_a_connection(api, admin, tenant, webhook_body):
    response = api.post("/api/v1/connections/", webhook_body, format="json")

    assert response.status_code == 201, response.content
    connection = Connection.objects.get(tenant=tenant)
    assert connection.connector == "webhook"
    assert connection.label == "Course pushes"


def test_a_created_connection_comes_back_with_a_webhook_path(api, admin, webhook_body):
    response = api.post("/api/v1/connections/", webhook_body, format="json")

    assert response.json()["webhook_path"].endswith(f"{response.json()['id']}/")


def test_an_unknown_connector_is_refused_by_name(api, admin):
    response = api.post(
        "/api/v1/connections/",
        {"connector": "blackboard-ultra", "label": "x", "config": {}},
        format="json",
    )

    assert response.status_code == 400
    body = response.content.decode()
    assert "blackboard-ultra" in body
    assert "canvas" in body


def test_config_is_validated_against_the_connector_not_accepted_blindly(api, admin):
    response = api.post(
        "/api/v1/connections/",
        {"connector": "canvas", "label": "Autumn term", "config": {}},
        format="json",
    )

    assert response.status_code == 400
    assert "config" in response.json()


def test_two_connections_cannot_share_a_label_on_one_connector(api, admin, webhook_body):
    api.post("/api/v1/connections/", webhook_body, format="json")
    response = api.post("/api/v1/connections/", webhook_body, format="json")

    assert response.status_code == 400
    assert "Course pushes" in response.content.decode()


def test_a_credential_is_stored_but_never_returned(api, admin, tenant):
    response = api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram",
            "label": "Class bot",
            "config": {"bot_token": "123:ABC"},
            "credentials": {"bot_token": "123:ABC-very-secret"},
        },
        format="json",
    )

    assert response.status_code == 201, response.content
    assert Connection.objects.get().credentials == {"bot_token": "123:ABC-very-secret"}
    assert "ABC-very-secret" not in response.content.decode()


def test_the_api_says_which_credentials_are_set_without_saying_what(api, admin):
    api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram",
            "label": "Class bot",
            "config": {"bot_token": "123:ABC"},
            "credentials": {"bot_token": "secret", "webhook_secret": "also-secret"},
        },
        format="json",
    )

    row = api.get("/api/v1/connections/").json()["results"][0]
    assert row["credential_keys"] == ["bot_token", "webhook_secret"]
    assert "secret" not in str(row["config"].values())


def test_editing_a_label_does_not_require_resending_the_token(api, admin):
    created = api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram",
            "label": "Class bot",
            "config": {"bot_token": "123:ABC"},
            "credentials": {"bot_token": "keep-me"},
        },
        format="json",
    ).json()

    response = api.patch(
        f"/api/v1/connections/{created['id']}/", {"label": "Renamed"}, format="json"
    )

    assert response.status_code == 200, response.content
    connection = Connection.objects.get()
    assert connection.label == "Renamed"
    assert connection.credentials == {"bot_token": "keep-me"}


def test_sending_null_removes_one_credential(api, admin):
    created = api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram",
            "label": "Class bot",
            "config": {"bot_token": "123:ABC"},
            "credentials": {"bot_token": "a", "legacy": "b"},
        },
        format="json",
    ).json()

    api.patch(
        f"/api/v1/connections/{created['id']}/",
        {"credentials": {"legacy": None}},
        format="json",
    )

    assert Connection.objects.get().credentials == {"bot_token": "a"}


def test_the_audit_log_records_the_change_without_the_secret(api, admin, tenant):
    api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram",
            "label": "Class bot",
            "config": {"bot_token": "123:ABC"},
            "credentials": {"bot_token": "do-not-log-me"},
        },
        format="json",
    )

    entry = AuditLog.objects.get(tenant=tenant, action="integration.connection.created")
    assert entry.payload["credential_keys"] == ["bot_token"]
    assert "do-not-log-me" not in str(entry.payload)
    assert "123:ABC" not in str(entry.payload)


def test_reading_connections_does_not_grant_creating_them(api, tenant, webhook_body):
    api.force_authenticate(user=_member(tenant, Role.INSTRUCTOR, "teacher"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    assert api.get("/api/v1/connections/").status_code == 200
    assert api.post("/api/v1/connections/", webhook_body, format="json").status_code == 403


def test_a_connection_from_another_tenant_is_not_editable(api, admin, webhook_body):
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(slug="rival", name="Rival")
    theirs = Connection.objects.create(tenant=other, connector="webhook", label="Theirs")

    response = api.patch(
        f"/api/v1/connections/{theirs.id}/", {"label": "Mine now"}, format="json"
    )

    assert response.status_code == 404
    theirs.refresh_from_db()
    assert theirs.label == "Theirs"


def test_deleting_records_what_was_deleted_before_it_goes(api, admin, tenant, webhook_body):
    created = api.post("/api/v1/connections/", webhook_body, format="json").json()

    assert api.delete(f"/api/v1/connections/{created['id']}/").status_code == 204
    assert not Connection.objects.filter(tenant=tenant).exists()
    entry = AuditLog.objects.get(tenant=tenant, action="integration.connection.deleted")
    assert entry.payload["label"] == "Course pushes"


def test_a_connector_cannot_be_swapped_under_an_existing_connection(api, admin, webhook_body):
    created = api.post("/api/v1/connections/", webhook_body, format="json").json()

    response = api.patch(
        f"/api/v1/connections/{created['id']}/", {"connector": "telegram"}, format="json"
    )

    assert response.status_code == 400
    assert "connector" in response.json()


def test_testing_a_sink_reports_its_config_without_delivering_anything(api, admin):
    created = api.post(
        "/api/v1/connections/",
        {
            "connector": "slack",
            "label": "Staff room",
            "config": {"channel": "#grading"},
        },
        format="json",
    ).json()

    body = api.post(f"/api/v1/connections/{created['id']}/test/").json()

    assert body["ok"] is True
    assert body["stage"] == "config"
    assert "sink" in body["detail"]


def test_the_catalogue_describes_every_installed_connector(api, admin):
    body = api.get("/api/v1/connectors/").json()

    by_name = {c["name"]: c for c in body["connectors"]}
    assert "telegram" in by_name and "canvas" in by_name
    assert by_name["telegram"]["required_config"], "a connector with no fields cannot be added"
    assert set(by_name["telegram"]) >= {
        "name",
        "title",
        "is_source",
        "is_sink",
        "events",
        "required_config",
        "secret_config",
        "supports_webhook",
    }


def test_a_secret_is_stripped_from_an_error_message(tenant):
    from gradellm.integrations.base import scrub

    connection = Connection.objects.create(
        tenant=tenant,
        connector="telegram",
        label="Bot",
        config={"bot_token": "7654321:AAH-this-is-the-token"},
        credentials={"bot_token": "7654321:AAH-this-is-the-token"},
    )

    message = scrub(
        "HTTPStatusError: 404 for url "
        "'https://api.telegram.org/bot7654321:AAH-this-is-the-token/getUpdates'",
        connection,
    )

    assert "7654321:AAH-this-is-the-token" not in message
    assert "[redacted]" in message
    assert "404" in message and "api.telegram.org" in message


def test_scrubbing_leaves_a_message_with_no_secret_in_it_alone(tenant):
    from gradellm.integrations.base import scrub

    connection = Connection.objects.create(
        tenant=tenant,
        connector="canvas",
        label="Term",
        credentials={"access_token": "a-long-enough-secret-value"},
    )

    message = "ConnectTimeout: the handshake operation timed out"
    assert scrub(message, connection) == message


def test_a_very_short_secret_does_not_censor_the_message(tenant):
    from gradellm.integrations.base import scrub

    connection = Connection.objects.create(
        tenant=tenant,
        connector="canvas",
        label="Term",
        credentials={"access_token": "the"},
    )

    assert scrub("the server refused the request", connection) == (
        "the server refused the request"
    )


def test_a_failing_poll_stores_a_scrubbed_error(tenant, monkeypatch):
    from gradellm.integrations.base import connector_registry
    from gradellm.integrations.models import SyncLog
    from gradellm.integrations.tasks import poll_connection

    connection = Connection.objects.create(
        tenant=tenant,
        connector="telegram",
        label="Bot",
        config={"bot_token": "7654321:AAH-secret-token"},
        credentials={"bot_token": "7654321:AAH-secret-token"},
    )

    def explode(self, connection, *, since=None):
        raise RuntimeError(
            "401 for url 'https://api.telegram.org/bot7654321:AAH-secret-token/getUpdates'"
        )

    monkeypatch.setattr(type(connector_registry.get("telegram")), "fetch", explode)
    poll_connection(str(connection.id))

    connection.refresh_from_db()
    assert "AAH-secret-token" not in connection.last_error
    assert "AAH-secret-token" not in SyncLog.objects.get(connection=connection).detail


def test_bot_connection_uses_write_only_credentials_for_required_settings(api, admin):
    response = api.post(
        "/api/v1/connections/",
        {
            "connector": "telegram_bot",
            "label": "Course bot",
            "credentials": {"bot_token": "example-test-token"},
            "config": {"acknowledge_receipt": False},
        },
        format="json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["capabilities"]["missing_config"] == []
    assert "example-test-token" not in response.content.decode()
    updated = api.patch(
        f"/api/v1/connections/{body['id']}/",
        {
            "config": {"use_webhook": True},
        },
        format="json",
    )
    assert updated.status_code == 200
    assert updated.json()["config"] == {"acknowledge_receipt": False, "use_webhook": True}


@pytest.mark.parametrize("name", ["ntfy", "gotify", "cloudevents"])
def test_notification_credentials_checked_on_save_and_probe(api, admin, tenant, name):
    config = {"endpoint_url": "https://notify.example.com"}
    if name == "ntfy":
        config["topic"] = "grading"
    payload = {"connector": name, "label": "Review", "config": config}
    for creds in ({}, {"token": "  "}):
        failed = api.post(
            "/api/v1/connections/", {**payload, "credentials": creds}, format="json"
        )
        assert failed.status_code == 400
        assert "token" in str(failed.json())

    payload["credentials"] = {"token": "notification-example-key"}
    created = api.post("/api/v1/connections/", payload, format="json")
    assert created.status_code == 201
    assert "notification-example-key" not in created.content.decode()
    path = f"/api/v1/connections/{created.json()['id']}/"
    assert api.post(path + "test/").json()["ok"]
    assert api.patch(path, {"credentials": {"token": None}}, format="json").status_code == 400

    connection = Connection.objects.get(tenant=tenant)
    connection.credentials = {}
    connection.save()
    assert api.get(path).json()["capabilities"]["missing_config"] == ["token"]
    assert api.post(path + "test/").json()["ok"] is False


@pytest.mark.parametrize(
    "config",
    [
        ["invalid"],
        {"endpoint_url": ["invalid"]},
        {"endpoint_url": "https://example.test:invalid"},
        {"endpoint_url": "https://[invalid"},
        {"endpoint_url": "not a url"},
    ],
)
def test_bad_endpoint_returns_field_error(api, admin, config):
    response = api.post(
        "/api/v1/connections/",
        {
            "connector": "gotify",
            "label": "QA",
            "config": config,
            "credentials": {"token": "mock"},
        },
        format="json",
    )
    assert response.status_code == 400
    assert "config" in response.json()
