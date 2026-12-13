from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
import uuid

import pytest

from gradellm.integrations.base import BaseConnector, FetchedSubmission, connector_registry
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.providers import register_all
from gradellm.integrations.webhooks import errors, signatures
from gradellm.integrations.webhooks.framework import MAX_BODY_BYTES, receive
from gradellm.integrations.webhooks.models import WebhookDelivery
from gradellm.submissions.services import IncomingFile

register_all()

pytestmark = pytest.mark.django_db

SECRET = "a-shared-secret"
BODY = b'{"event":"push","after":"deadbeef"}'


def sha256_hex(secret: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


class TestSchemes:
    def test_github_accepts_its_own_signature_and_rejects_a_forged_one(self):
        headers = {"X-Hub-Signature-256": "sha256=" + sha256_hex(SECRET, BODY)}
        assert (
            signatures.verify("github", secret=SECRET, headers=headers, body=BODY).valid is True
        )

        assert (
            signatures.verify(
                "github",
                secret=SECRET,
                headers={"X-Hub-Signature-256": "sha256=" + "0" * 64},
                body=BODY,
            ).valid
            is False
        )
        assert (
            signatures.verify(
                "github",
                secret=SECRET,
                headers={"X-Hub-Signature-256": "sha256=" + sha256_hex(SECRET, b"{}")},
                body=BODY,
            ).valid
            is False
        )

    def test_header_names_are_matched_case_insensitively(self):
        headers = {"x-hub-signature-256": "sha256=" + sha256_hex(SECRET, BODY)}
        assert signatures.verify("github", secret=SECRET, headers=headers, body=BODY).valid

    def test_slack_signs_the_timestamp_with_the_body(self):
        stamp = str(int(time.time()))
        signature = "v0=" + sha256_hex(SECRET, f"v0:{stamp}:".encode() + BODY)
        headers = {"X-Slack-Request-Timestamp": stamp, "X-Slack-Signature": signature}

        result = signatures.verify("slack", secret=SECRET, headers=headers, body=BODY)
        assert result.valid is True
        assert result.timestamp == int(stamp)

    def test_slack_rejects_a_captured_delivery_replayed_later(self):
        stale = str(int(time.time()) - 3600)
        signature = "v0=" + sha256_hex(SECRET, f"v0:{stale}:".encode() + BODY)
        result = signatures.verify(
            "slack",
            secret=SECRET,
            headers={"X-Slack-Request-Timestamp": stale, "X-Slack-Signature": signature},
            body=BODY,
        )
        assert result.valid is False
        assert "outside" in result.reason

    def test_standard_webhooks_accepts_any_of_the_offered_versions(self):
        secret_bytes = b"0123456789abcdef0123456789abcdef"
        secret = "whsec_" + base64.b64encode(secret_bytes).decode()
        message_id = "msg_2b1c"
        stamp = str(int(time.time()))
        signed = f"{message_id}.{stamp}.".encode() + BODY
        good = base64.b64encode(
            hmac.new(secret_bytes, signed, hashlib.sha256).digest()
        ).decode()

        headers = {
            "webhook-id": message_id,
            "webhook-timestamp": stamp,
            "webhook-signature": f"v1,{base64.b64encode(b'stale').decode()} v1,{good}",
        }
        assert signatures.verify(
            "standard_webhooks", secret=secret, headers=headers, body=BODY
        ).valid

        headers["webhook-signature"] = f"v1,{base64.b64encode(b'nope').decode()}"
        assert not signatures.verify(
            "standard_webhooks", secret=secret, headers=headers, body=BODY
        ).valid

    def test_the_generic_scheme_covers_signed_bodies_with_and_without_a_timestamp(self):
        plain = {"X-GradeLLM-Signature": "sha256=" + sha256_hex(SECRET, BODY)}
        assert signatures.verify("hmac_sha256", secret=SECRET, headers=plain, body=BODY).valid

        stamp = str(int(time.time()))
        timestamped = {
            "X-GradeLLM-Timestamp": stamp,
            "X-GradeLLM-Signature": sha256_hex(SECRET, f"{stamp}.".encode() + BODY),
        }
        assert signatures.verify(
            "hmac_sha256", secret=SECRET, headers=timestamped, body=BODY
        ).valid

        old = str(int(time.time()) - 4000)
        replayed = {
            "X-GradeLLM-Timestamp": old,
            "X-GradeLLM-Signature": sha256_hex(SECRET, f"{old}.".encode() + BODY),
        }
        assert not signatures.verify(
            "hmac_sha256", secret=SECRET, headers=replayed, body=BODY
        ).valid

    def test_a_shared_secret_is_compared_not_echoed(self):
        header = "X-Telegram-Bot-Api-Secret-Token"
        assert signatures.verify(
            "shared_secret",
            secret=SECRET,
            headers={header: SECRET},
            body=BODY,
            header=header,
        ).valid
        assert not signatures.verify(
            "shared_secret",
            secret=SECRET,
            headers={header: SECRET + "x"},
            body=BODY,
            header=header,
        ).valid

    def test_an_unknown_scheme_and_a_missing_secret_both_fail_closed(self):
        assert not signatures.verify("magic", secret=SECRET, headers={}, body=BODY).valid
        assert not signatures.verify("github", secret="", headers={}, body=BODY).valid
        assert signatures.verify("none", secret="", headers={}, body=BODY).valid


class TestIdempotencyKeys:
    def test_a_vendor_delivery_id_wins_over_the_body_digest(self):
        key = signatures.idempotency_key({"X-GitHub-Delivery": "abc-123"}, BODY)
        assert key == "x-github-delivery:abc-123"

    def test_two_identical_bodies_collapse_when_there_is_no_delivery_id(self):
        assert signatures.idempotency_key({}, BODY) == signatures.idempotency_key({}, BODY)
        assert signatures.idempotency_key({}, BODY) != signatures.idempotency_key({}, b"{}")
        assert signatures.idempotency_key({}, BODY).startswith("body:")


class RecordingConnector(BaseConnector):
    name = "wh_probe"
    title = "Webhook probe"
    version = "1.0.0"
    is_source = True
    supports_webhook = True
    webhook_scheme = "hmac_sha256"
    webhook_secret_key = "webhook_secret"

    calls: list[bytes] = []
    explode = False

    def handle_webhook(self, connection, *, headers, body):
        RecordingConnector.calls.append(body)
        if RecordingConnector.explode:
            raise RuntimeError("downstream is down")
        payload = json.loads(body or b"{}")
        return [
            FetchedSubmission(
                external_ref=f"probe:{payload.get('after', 'x')}",
                files=[IncomingFile(path="main.py", data=b"x = 1\n")],
                learner_name="Probe",
                external_learner_id="p-1",
            )
        ]


@pytest.fixture
def probe():
    connector = RecordingConnector()
    RecordingConnector.calls = []
    RecordingConnector.explode = False
    connector_registry.register("wh_probe", connector, override=True)
    yield connector
    connector_registry.unregister("wh_probe")


@pytest.fixture
def probe_connection(tenant, assignment, probe):
    return Connection.objects.create(
        tenant=tenant,
        connector="wh_probe",
        label="probe",
        config={"default_assignment": assignment.slug, "auto_evaluate": False},
        credentials={"webhook_secret": SECRET},
    )


def signed_headers(body: bytes = BODY, *, delivery_id: str = "") -> dict:
    headers = {"X-GradeLLM-Signature": "sha256=" + sha256_hex(SECRET, body)}
    if delivery_id:
        headers["X-Request-Id"] = delivery_id
    return headers


class TestRouting:
    def test_an_unknown_endpoint_is_a_structured_404(self):
        result = receive(uuid.uuid4(), headers={}, body=b"{}")
        assert result.http_status == 404
        assert result.body["error"]["code"] == errors.UNKNOWN_CONNECTION
        assert result.body["accepted"] is False

    def test_a_deactivated_endpoint_is_refused_and_recorded(self, probe_connection):
        probe_connection.is_active = False
        probe_connection.save()

        result = receive(probe_connection.id, headers=signed_headers(), body=BODY)
        assert result.http_status == 404
        assert result.body["error"]["code"] == errors.CONNECTION_INACTIVE
        assert result.delivery.status == WebhookDelivery.Status.REJECTED

    def test_a_connector_that_does_not_take_pushes_is_refused(self, tenant):
        connection = Connection.objects.create(
            tenant=tenant, connector="slack_blocks", label="chat", config={"channel": "C1"}
        )
        result = receive(connection.id, headers={}, body=b"{}")
        assert result.http_status == 400
        assert result.body["error"]["code"] == errors.UNSUPPORTED_CONNECTOR

    def test_an_oversized_body_is_refused_before_it_is_hashed(self, probe_connection):
        result = receive(probe_connection.id, headers={}, body=b"x" * (MAX_BODY_BYTES + 1))
        assert result.http_status == 413
        assert result.body["error"]["code"] == errors.PAYLOAD_TOO_LARGE
        assert RecordingConnector.calls == []
        assert result.delivery.body_bytes == 0


class TestVerification:
    def test_a_valid_delivery_is_ingested_and_audited(self, probe_connection):
        from gradellm.submissions.models import Submission

        result = receive(probe_connection.id, headers=signed_headers(), body=BODY)

        assert result.http_status == 200
        assert result.body == {"accepted": True, "duplicate": False, "ingested": 1}
        assert Submission.objects.filter(external_ref="probe:deadbeef").count() == 1

        delivery = result.delivery
        assert delivery.status == WebhookDelivery.Status.ACCEPTED
        assert delivery.signature_scheme == "hmac_sha256"
        assert delivery.ingested == 1
        assert delivery.body_sha256 == hashlib.sha256(BODY).hexdigest()
        assert delivery.body_bytes == len(BODY)
        assert SyncLog.objects.filter(direction="inbound", succeeded=True).count() == 1

    def test_a_forged_signature_is_refused_and_nothing_runs(self, probe_connection):
        result = receive(
            probe_connection.id,
            headers={"X-GradeLLM-Signature": "sha256=" + "0" * 64},
            body=BODY,
        )
        assert result.http_status == 401
        assert result.body["error"]["code"] == errors.INVALID_SIGNATURE
        assert RecordingConnector.calls == []
        assert result.delivery.status == WebhookDelivery.Status.REJECTED
        assert result.delivery.reason_code == errors.INVALID_SIGNATURE

    def test_a_missing_signature_is_distinguished_from_a_wrong_one(self, probe_connection):
        result = receive(probe_connection.id, headers={}, body=BODY)
        assert result.http_status == 401
        assert result.body["error"]["code"] == errors.MISSING_SIGNATURE

    def test_a_replayed_delivery_outside_the_window_is_refused(self, probe_connection):
        old = str(int(time.time()) - 4000)
        result = receive(
            probe_connection.id,
            headers={
                "X-GradeLLM-Timestamp": old,
                "X-GradeLLM-Signature": sha256_hex(SECRET, f"{old}.".encode() + BODY),
            },
            body=BODY,
        )
        assert result.http_status == 401
        assert result.body["error"]["code"] == errors.STALE_TIMESTAMP

    def test_an_unconfigured_secret_is_our_fault_not_the_senders(self, probe_connection):
        probe_connection.credentials = {}
        probe_connection.save()

        result = receive(probe_connection.id, headers=signed_headers(), body=BODY)
        assert result.http_status == 500
        assert result.body["error"]["code"] == errors.NO_SECRET_CONFIGURED


class TestIdempotency:
    def test_a_redelivery_does_not_ingest_twice(self, probe_connection):
        from gradellm.submissions.models import Submission

        headers = signed_headers(delivery_id="d-1")
        first = receive(probe_connection.id, headers=headers, body=BODY)
        second = receive(probe_connection.id, headers=headers, body=BODY)

        assert first.body["ingested"] == 1
        assert second.http_status == 200
        assert second.body == {"accepted": True, "duplicate": True, "ingested": 0}
        assert len(RecordingConnector.calls) == 1
        assert Submission.objects.filter(external_ref="probe:deadbeef").count() == 1
        assert second.delivery.status == WebhookDelivery.Status.DUPLICATE

    def test_the_vendors_delivery_id_identifies_the_delivery_not_the_body(
        self, probe_connection
    ):
        receive(probe_connection.id, headers=signed_headers(delivery_id="d-2"), body=BODY)
        other = b'{"event":"push","after":"deadbeef","extra":1}'
        second = receive(
            probe_connection.id,
            headers=signed_headers(other, delivery_id="d-2"),
            body=other,
        )
        assert second.body["duplicate"] is True

    def test_two_different_deliveries_both_go_through(self, probe_connection):
        first = receive(probe_connection.id, headers=signed_headers(delivery_id="a"), body=BODY)
        other = b'{"event":"push","after":"cafe"}'
        second = receive(
            probe_connection.id, headers=signed_headers(other, delivery_id="b"), body=other
        )
        assert first.body["ingested"] == 1
        assert second.body["ingested"] == 1

    def test_a_failed_delivery_may_be_retried_by_the_sender(self, probe_connection):
        RecordingConnector.explode = True
        headers = signed_headers(delivery_id="d-3")
        failed = receive(probe_connection.id, headers=headers, body=BODY)

        assert failed.http_status == 500
        assert failed.body["error"]["code"] == errors.HANDLER_FAILED
        failed.delivery.refresh_from_db()
        assert failed.delivery.status == WebhookDelivery.Status.FAILED
        assert SyncLog.objects.filter(direction="inbound", succeeded=False).count() == 1

        RecordingConnector.explode = False
        retried = receive(probe_connection.id, headers=headers, body=BODY)
        assert retried.http_status == 200
        assert retried.body["ingested"] == 1


class TestRateLimiting:
    def test_a_flood_is_cut_off_with_a_retry_after(self, probe_connection):
        probe_connection.config = {**probe_connection.config, "webhook_rate_limit": 2}
        probe_connection.save()

        results = [
            receive(
                probe_connection.id,
                headers=signed_headers(delivery_id=f"n-{index}"),
                body=BODY,
            )
            for index in range(3)
        ]
        assert [result.http_status for result in results] == [200, 200, 429]

        refused = results[-1]
        assert refused.body["error"]["code"] == errors.RATE_LIMITED
        assert refused.body["error"]["retry_after"] >= 0
        assert refused.headers["Retry-After"] == str(refused.body["error"]["retry_after"])
        assert refused.headers["X-RateLimit-Limit"] == "2"
        assert refused.delivery.status == WebhookDelivery.Status.RATE_LIMITED
        assert len(RecordingConnector.calls) == 2

    def test_the_limit_is_per_connection_not_per_tenant(self, tenant, assignment, probe):
        first, second = (
            Connection.objects.create(
                tenant=tenant,
                connector="wh_probe",
                label=label,
                config={
                    "default_assignment": assignment.slug,
                    "auto_evaluate": False,
                    "webhook_rate_limit": 1,
                },
                credentials={"webhook_secret": SECRET},
            )
            for label in ("one", "two")
        )
        assert (
            receive(first.id, headers=signed_headers(delivery_id="x"), body=BODY).http_status
            == 200
        )
        assert (
            receive(first.id, headers=signed_headers(delivery_id="y"), body=BODY).http_status
            == 429
        )
        assert (
            receive(second.id, headers=signed_headers(delivery_id="z"), body=BODY).http_status
            == 200
        )


class TestBuiltInConnectorsStillWork:
    def test_github_verifies_inside_its_own_handler(self, tenant, assignment, monkeypatch):
        from gradellm.integrations.connectors import GithubConnector

        monkeypatch.setattr(
            GithubConnector, "_download_tree", lambda self, connection, repository, ref: []
        )
        connection = Connection.objects.create(
            tenant=tenant,
            connector="github",
            label="repo",
            config={"repository": "org/repo", "default_assignment": assignment.slug},
            credentials={"webhook_secret": SECRET},
        )
        body = json.dumps({"after": "abc123", "repository": {"full_name": "org/repo"}}).encode()

        good = receive(
            connection.id,
            headers={"X-Hub-Signature-256": "sha256=" + sha256_hex(SECRET, body)},
            body=body,
        )
        assert good.http_status == 200
        assert good.delivery.signature_scheme == "github"

        forged = receive(
            connection.id,
            headers={"X-Hub-Signature-256": "sha256=" + "0" * 64},
            body=body,
        )
        assert forged.http_status == 401


@pytest.mark.urls("gradellm.integrations.webhooks.views")
class TestHttpEdge:
    def test_a_signed_post_is_accepted_over_http(self, client, probe_connection):
        response = client.post(
            f"/{probe_connection.id}/",
            data=BODY,
            content_type="application/json",
            HTTP_X_GRADELLM_SIGNATURE="sha256=" + sha256_hex(SECRET, BODY),
            HTTP_X_REQUEST_ID="http-1",
        )
        assert response.status_code == 200
        assert response.json() == {"accepted": True, "duplicate": False, "ingested": 1}

    def test_a_refusal_carries_its_code_and_headers(self, client, probe_connection):
        probe_connection.config = {**probe_connection.config, "webhook_rate_limit": 1}
        probe_connection.save()

        client.post(
            f"/{probe_connection.id}/",
            data=BODY,
            content_type="application/json",
            HTTP_X_GRADELLM_SIGNATURE="sha256=" + sha256_hex(SECRET, BODY),
            HTTP_X_REQUEST_ID="http-2",
        )
        response = client.post(
            f"/{probe_connection.id}/",
            data=BODY,
            content_type="application/json",
            HTTP_X_GRADELLM_SIGNATURE="sha256=" + sha256_hex(SECRET, BODY),
            HTTP_X_REQUEST_ID="http-3",
        )
        assert response.status_code == 429
        assert response.json()["error"]["code"] == errors.RATE_LIMITED
        assert response["Retry-After"]

    def test_an_unsigned_post_is_a_401_not_a_500(self, client, probe_connection):
        response = client.post(
            f"/{probe_connection.id}/", data=BODY, content_type="application/json"
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == errors.MISSING_SIGNATURE


@pytest.mark.django_db
def test_an_unparseable_body_is_refused_rather_than_failed(tenant):
    from gradellm.integrations.models import Connection
    from gradellm.integrations.webhooks.framework import receive
    from gradellm.integrations.webhooks.models import WebhookDelivery

    connection = Connection.objects.create(
        tenant=tenant, connector="telegram", label="Bot", config={"bot_token": "t"}
    )

    result = receive(
        str(connection.id),
        headers={"content-type": "application/json"},
        body=b"this is not json",
        remote_addr="203.0.113.9",
    )

    assert result.http_status == 400
    assert result.body["error"]["code"] == "malformed_payload"
    delivery = WebhookDelivery.objects.get(connection=connection)
    assert delivery.status == WebhookDelivery.Status.REJECTED


@pytest.mark.django_db
def test_a_malformed_body_does_not_count_towards_the_failure_alert(tenant, monkeypatch):
    from gradellm.integrations.models import Connection
    from gradellm.integrations.webhooks import framework

    connection = Connection.objects.create(
        tenant=tenant, connector="telegram", label="Bot", config={"bot_token": "t"}
    )
    alerts: list[str] = []
    monkeypatch.setattr(
        framework,
        "_report_repeated_failures",
        lambda connection, detail: alerts.append(detail),
    )

    for _ in range(5):
        framework.receive(
            str(connection.id),
            headers={"content-type": "application/json"},
            body=b"{{{",
            remote_addr="203.0.113.9",
        )

    assert alerts == []
