from __future__ import annotations

import hashlib
import hmac
import json

import pytest

from gradellm.integrations.base import BaseConnector, DeliveryResult, connector_registry
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.registry import available_connectors, notify_connectors

pytestmark = pytest.mark.django_db


class TestRegistry:
    def test_the_expected_connectors_are_registered(self):
        names = {row["name"] for row in available_connectors()}
        expected = {
            "telegram",
            "moodle",
            "quera",
            "juniora",
            "github",
            "gitlab",
            "bitbucket",
            "canvas",
            "google_classroom",
            "blackboard",
            "lti_ags",
            "s3",
            "google_drive",
            "figma",
            "slack",
            "discord",
            "teams",
            "notion",
            "webhook",
        }
        assert expected <= names, f"missing: {sorted(expected - names)}"

    def test_every_connector_declares_a_direction(self):
        for connector in connector_registry.all():
            assert connector.is_source or connector.is_sink, connector.name

    def test_every_sink_declares_the_events_it_handles(self):
        for connector in connector_registry.all():
            if connector.is_sink:
                assert connector.events, f"{connector.name} is a sink with no events"

    def test_webhook_connectors_implement_the_handler(self):
        for connector in connector_registry.all():
            if not connector.supports_webhook:
                continue
            assert (
                type(connector).handle_webhook is not BaseConnector.handle_webhook
            ), f"{connector.name} claims webhook support but does not implement it"

    def test_required_config_is_validated(self):
        canvas = connector_registry.get("canvas")
        assert canvas.validate_config({}) == ["base_url", "course_id"]
        assert canvas.validate_config({"base_url": "x", "course_id": "1"}) == []


class TestConnectionModel:
    def test_secrets_are_masked_in_the_safe_view(self, tenant):
        connection = Connection.objects.create(
            tenant=tenant,
            connector="telegram",
            label="bot",
            config={"bot_token": "super-secret", "notify_chat_id": "42"},
        )
        safe = connection.safe_config()
        assert safe["bot_token"] == "********"
        assert safe["notify_chat_id"] == "42"

    def test_label_is_unique_per_connector_and_tenant(self, tenant):
        from django.db import IntegrityError

        Connection.objects.create(tenant=tenant, connector="slack", label="main")
        with pytest.raises(IntegrityError):
            Connection.objects.create(tenant=tenant, connector="slack", label="main")


class TestDispatch:
    def _stub_sink(self, monkeypatch, *, delivered=True, raises=False):
        calls: list[dict] = []

        class StubSink(BaseConnector):
            name = "stub-sink"
            is_sink = True
            events = ("run.needs_review",)

            def deliver(self, connection, *, event, payload):
                if raises:
                    raise RuntimeError("connector exploded")
                calls.append({"event": event, "payload": payload})
                return DeliveryResult(delivered=delivered, detail="" if delivered else "nope")

        connector_registry.register("stub-sink", StubSink(), override=True)
        monkeypatch.setattr(connector_registry, "unregister", connector_registry.unregister)
        return calls

    def test_only_subscribed_connections_receive_an_event(self, tenant, monkeypatch):
        calls = self._stub_sink(monkeypatch)
        Connection.objects.create(
            tenant=tenant,
            connector="stub-sink",
            label="subscribed",
            subscribed_events=["run.needs_review"],
        )
        Connection.objects.create(
            tenant=tenant,
            connector="stub-sink",
            label="not-subscribed",
            subscribed_events=["grade.released"],
        )

        delivered = notify_connectors(tenant, event="run.needs_review", payload={"x": 1})
        assert delivered == 1
        assert len(calls) == 1
        connector_registry.unregister("stub-sink")

    def test_subscription_is_restricted_by_tenant_routing(self, tenant, monkeypatch):
        from gradellm.configuration.services import save_configuration

        self._stub_sink(monkeypatch)
        try:
            Connection.objects.create(
                tenant=tenant,
                connector="stub-sink",
                label="ops",
                subscribed_events=["run.completed", "grade.released"],
            )
            assert notify_connectors(tenant, event="run.completed", payload={}) == 1
            save_configuration(tenant, {"integrations": {"notify_events": ["grade.released"]}})
            assert notify_connectors(tenant, event="run.completed", payload={}) == 0
            assert notify_connectors(tenant, event="grade.released", payload={}) == 1
        finally:
            connector_registry.unregister("stub-sink")

    def test_a_failing_connector_never_propagates(self, tenant, monkeypatch):
        self._stub_sink(monkeypatch, raises=True)
        Connection.objects.create(
            tenant=tenant,
            connector="stub-sink",
            label="broken",
            subscribed_events=["run.needs_review"],
        )

        delivered = notify_connectors(tenant, event="run.needs_review", payload={})
        assert delivered == 0

        log = SyncLog.objects.get(direction="outbound")
        assert log.succeeded is False
        assert "connector exploded" in log.detail
        connector_registry.unregister("stub-sink")

    def test_inactive_connections_are_skipped(self, tenant, monkeypatch):
        calls = self._stub_sink(monkeypatch)
        Connection.objects.create(
            tenant=tenant,
            connector="stub-sink",
            label="off",
            is_active=False,
            subscribed_events=["run.needs_review"],
        )
        assert notify_connectors(tenant, event="run.needs_review", payload={}) == 0
        assert calls == []
        connector_registry.unregister("stub-sink")


class TestIngest:
    def test_fetched_submissions_become_submissions_and_runs(self, tenant, assignment):
        from gradellm.integrations.base import FetchedSubmission
        from gradellm.integrations.tasks import ingest_fetched
        from gradellm.submissions.services import IncomingFile

        connection = Connection.objects.create(
            tenant=tenant,
            connector="webhook",
            label="test",
            config={"default_assignment": assignment.slug, "auto_evaluate": False},
        )
        created = ingest_fetched(
            connection,
            [
                FetchedSubmission(
                    external_ref="ext-1",
                    files=[IncomingFile(path="main.py", data=b"x = 1\n")],
                    learner_name="Alan Turing",
                    external_learner_id="u-1",
                )
            ],
        )

        assert len(created) == 1
        submission = created[0]
        assert submission.external_ref == "ext-1"
        assert submission.learner.display_name == "Alan Turing"
        assert submission.learner.external_ids == {"webhook": "u-1"}

    def test_reingesting_the_same_ref_updates_rather_than_duplicates(self, tenant, assignment):
        from gradellm.integrations.base import FetchedSubmission
        from gradellm.integrations.tasks import ingest_fetched
        from gradellm.submissions.models import Submission
        from gradellm.submissions.services import IncomingFile

        connection = Connection.objects.create(
            tenant=tenant,
            connector="webhook",
            label="t",
            config={"default_assignment": assignment.slug, "auto_evaluate": False},
        )
        fetched = FetchedSubmission(
            external_ref="same-ref",
            files=[IncomingFile(path="a.py", data=b"x = 1\n")],
        )
        ingest_fetched(connection, [fetched])
        ingest_fetched(connection, [fetched])

        assert Submission.objects.filter(external_ref="same-ref").count() == 1
        assert Submission.objects.get(external_ref="same-ref").attempt == 2

    def test_an_unmappable_assignment_is_skipped_not_crashed(self, tenant):
        from gradellm.integrations.base import FetchedSubmission
        from gradellm.integrations.tasks import ingest_fetched
        from gradellm.submissions.services import IncomingFile

        connection = Connection.objects.create(
            tenant=tenant, connector="webhook", label="t", config={}
        )
        created = ingest_fetched(
            connection,
            [FetchedSubmission(external_ref="x", files=[IncomingFile(path="a.py", data=b"x")])],
        )
        assert created == []


class TestWebhookEndpoint:
    def test_github_rejects_a_bad_signature(self, tenant, client):
        connection = Connection.objects.create(
            tenant=tenant,
            connector="github",
            label="repo",
            config={"repository": "org/repo"},
            credentials={"webhook_secret": "shhh"},
        )
        response = client.post(
            f"/api/v1/webhooks/{connection.id}/",
            data=json.dumps({"after": "abc123"}),
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256="sha256=wrong",
        )
        assert response.status_code == 401

    def test_github_accepts_a_correct_signature(self, tenant, assignment, client, monkeypatch):
        from gradellm.integrations.connectors import GithubConnector

        monkeypatch.setattr(
            GithubConnector,
            "_download_tree",
            lambda self, connection, repository, ref: [],
        )
        connection = Connection.objects.create(
            tenant=tenant,
            connector="github",
            label="repo",
            config={"repository": "org/repo", "default_assignment": assignment.slug},
            credentials={"webhook_secret": "shhh"},
        )
        body = json.dumps({"after": "abc123", "repository": {"full_name": "org/repo"}}).encode()
        signature = "sha256=" + hmac.new(b"shhh", body, hashlib.sha256).hexdigest()

        response = client.post(
            f"/api/v1/webhooks/{connection.id}/",
            data=body,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=signature,
        )
        assert response.status_code == 200
        assert response.json()["accepted"] is True

    def test_unknown_connection_is_a_404(self, client):
        import uuid

        response = client.post(
            f"/api/v1/webhooks/{uuid.uuid4()}/",
            data="{}",
            content_type="application/json",
        )
        assert response.status_code == 404

    def test_a_non_webhook_connector_is_refused(self, tenant, client):
        connection = Connection.objects.create(tenant=tenant, connector="slack", label="chat")
        response = client.post(
            f"/api/v1/webhooks/{connection.id}/",
            data="{}",
            content_type="application/json",
        )
        assert response.status_code == 400


class TestTelegram:
    def test_a_pasted_code_block_becomes_a_submission(self, tenant, assignment):
        from gradellm.integrations.connectors import TelegramConnector

        connection = Connection.objects.create(
            tenant=tenant,
            connector="telegram",
            label="bot",
            config={"default_assignment": assignment.slug},
            credentials={"bot_token": "t"},
        )
        message = {
            "message_id": 5,
            "chat": {"id": 99},
            "from": {"id": 7, "first_name": "Reza", "username": "reza"},
            "text": "```python\ndef add(a, b):\n    return a + b\n```",
        }
        fetched = TelegramConnector()._to_submission(None, "t", connection, message)

        assert fetched is not None
        assert fetched.external_ref == "tg:99:5"
        assert fetched.learner_name == "Reza"
        assert fetched.external_learner_id == "7"
        content = fetched.files[0].data.decode()
        assert content.startswith("def add")
        assert "```" not in content

    def test_a_message_with_no_content_is_ignored(self, tenant):
        from gradellm.integrations.connectors import TelegramConnector

        connection = Connection.objects.create(
            tenant=tenant, connector="telegram", label="bot", credentials={"bot_token": "t"}
        )
        message = {"message_id": 1, "chat": {"id": 1}, "from": {"id": 1}}
        assert TelegramConnector()._to_submission(None, "t", connection, message) is None


def test_poll_retry_resumes_from_last_successful_cursor(tenant, monkeypatch):
    from datetime import timedelta

    from django.utils import timezone

    from gradellm.integrations.tasks import poll_connection
    from gradellm.observability.metrics import connector_syncs

    cursor = timezone.now() - timedelta(days=1)
    connection = Connection.objects.create(
        tenant=tenant, connector="moodle", label="class", last_synced_at=cursor
    )
    attempted = []

    def fetch(connection, *, since):
        attempted.append(since)
        if len(attempted) == 1:
            raise TimeoutError()
        return []

    monkeypatch.setattr(connector_registry.get("moodle"), "fetch", fetch)
    failed = connector_syncs.labels("moodle", "error")
    completed = connector_syncs.labels("moodle", "ok")
    initial = (failed._value.get(), completed._value.get())
    assert poll_connection(str(connection.pk))["ok"] is False
    connection.refresh_from_db()
    assert connection.last_synced_at == cursor
    assert poll_connection(str(connection.pk))["ok"] is True
    connection.refresh_from_db()
    assert attempted == [cursor, cursor]
    assert connection.last_synced_at > cursor
    assert (failed._value.get(), completed._value.get()) == (initial[0] + 1, initial[1] + 1)
    connection.is_active = False
    connection.save(update_fields=["is_active"])
    assert "skipped" in poll_connection(str(connection.pk))
    assert len(attempted) == 2
