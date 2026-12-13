from __future__ import annotations

import json
import socket

import httpx
import pytest

from gradellm.integrations.base import connector_registry
from gradellm.integrations.catalogue_dev import DEV_SPECS
from gradellm.integrations.catalogue_extensions import EXTENSION_SPECS
from gradellm.integrations.catalogue_lms import LMS_SPECS
from gradellm.integrations.catalogue_notify import NOTIFY_SPECS
from gradellm.integrations.catalogue_work import WORK_SPECS
from gradellm.integrations.models import Connection

pytestmark = pytest.mark.django_db

ALL_SPECS = [*NOTIFY_SPECS, *WORK_SPECS, *LMS_SPECS, *DEV_SPECS, *EXTENSION_SPECS]
SPEC_IDS = [spec.name for spec in ALL_SPECS]

PAYLOAD = {
    "run_id": "9f9a943b-6273-45ce-8166-02826a6ef4fc",
    "learner": "Sara Karimi",
    "learner_id": "3312",
    "points": 87.5,
    "max_points": 100,
    "letter": "B+",
    "confidence": 0.62,
    "pass_mark": 0.6,
    "feedback": "Correct, but the eviction path is untested.",
    "reasons": ["low confidence", "judge disagreement"],
}


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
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


@pytest.fixture
def wire(monkeypatch):
    sent: list[httpx.Request] = []
    status = {"code": 200, "raise": None}

    def fake_request(self, method, url, **kwargs):
        request = httpx.Request(
            method,
            url,
            headers=self.headers,
            json=kwargs.get("json"),
            data=kwargs.get("data"),
        )
        sent.append(request)
        if status["raise"]:
            raise status["raise"]
        return httpx.Response(
            status["code"],
            request=request,
            json=status.get("receipt", {"status": 1, "errcode": 0, "code": 0, "failed": 0}),
        )

    monkeypatch.setattr(httpx.Client, "request", fake_request)
    return type("Wire", (), {"sent": sent, "status": status})


def _connection(tenant, spec):
    urlish = {
        "base_url": "https://platform.example.com",
        "url": "https://platform.example.com/hook",
        "webhook_url": "https://hooks.example.com/T000/B000/xxxx",
        "callback_url": "https://platform.example.com/callback",
        "put_url": "https://storage.example.com/reports/run.json?sig=abc",
        "sas_url": "https://account.blob.example.com/c/run.json?sig=abc",
        "publish_url": "https://sns.example.com/",
        "endpoint_url": "https://events.example.com/",
        "dsn_ingest_url": "https://sentry.example.com/api/1/store/",
    }
    config = {}
    for key in getattr(spec, "required_config", ()):
        if key in urlish:
            config[key] = urlish[key]
        elif key.endswith("_id"):
            config[key] = "1001"
        else:
            config[key] = f"{key}-value"

    secrets = {key: f"secret-{key}" for key in getattr(spec, "secret_config", ())}
    if hasattr(spec, "url_key"):
        secrets[spec.url_key] = urlish["webhook_url"]

    return Connection(
        tenant=tenant,
        connector=spec.name,
        label=f"{spec.name} test",
        config=config,
        credentials=secrets,
        subscribed_events=list(spec.events),
    )


def test_the_catalogue_is_actually_installed():
    missing = [spec.name for spec in ALL_SPECS if spec.name not in connector_registry]
    assert not missing, f"declared but not registered: {missing}"


def test_there_are_more_than_a_hundred_connectors():
    assert len(connector_registry.names()) >= 100


def test_no_two_connectors_share_a_name():
    names = [spec.name for spec in ALL_SPECS]
    duplicates = {name for name in names if names.count(name) > 1}
    assert not duplicates, f"duplicate rows: {duplicates}"


def test_the_catalogue_never_shadows_a_hand_written_connector():
    hand_written = {"telegram", "canvas", "moodle", "github", "gitlab", "slack", "discord"}
    assert not hand_written & {spec.name for spec in ALL_SPECS}


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_every_connector_describes_itself(spec):
    described = connector_registry.get(spec.name).describe()

    assert described["title"], f"{spec.name} has no title"
    assert described["is_source"] or described["is_sink"]
    assert described["events"], f"{spec.name} subscribes to nothing"


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_every_connector_makes_a_well_formed_request(spec, tenant, wire):
    connector = connector_registry.get(spec.name)
    connection = _connection(tenant, spec)

    result = connector.deliver(connection, event=spec.events[0], payload=dict(PAYLOAD))

    assert result.delivered, f"{spec.name} failed on a good configuration: {result.detail}"
    assert len(wire.sent) == 1, f"{spec.name} made {len(wire.sent)} requests"
    request = wire.sent[0]
    assert request.method in {"POST", "PUT", "PATCH"}
    assert str(request.url).startswith("http")


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_every_body_survives_json(spec, tenant, wire):
    connector = connector_registry.get(spec.name)
    connection = _connection(tenant, spec)

    for event in spec.events:
        wire.sent.clear()
        result = connector.deliver(connection, event=event, payload=dict(PAYLOAD))
        assert result.delivered, f"{spec.name} failed on {event}: {result.detail}"
        body = wire.sent[0].content
        if body.startswith((b"{", b"[")):
            json.loads(body.decode())


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_the_request_goes_to_the_address_the_gate_approved(spec, tenant, wire):
    connector = connector_registry.get(spec.name)
    connection = _connection(tenant, spec)

    connector.deliver(connection, event=spec.events[0], payload=dict(PAYLOAD))

    request = wire.sent[0]
    assert request.url.host == "93.184.216.34"
    assert "." in request.headers["Host"]
    assert request.headers["Host"] != "93.184.216.34"


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_a_platform_returning_an_error_is_reported_not_raised(spec, tenant, wire):
    wire.status["code"] = 503
    connector = connector_registry.get(spec.name)

    result = connector.deliver(
        _connection(tenant, spec), event=spec.events[0], payload=dict(PAYLOAD)
    )

    assert result.delivered is False
    assert "503" in result.detail


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_a_network_failure_is_reported_not_raised(spec, tenant, wire):
    wire.status["raise"] = httpx.ConnectError("connection refused")
    connector = connector_registry.get(spec.name)

    result = connector.deliver(
        _connection(tenant, spec), event=spec.events[0], payload=dict(PAYLOAD)
    )

    assert result.delivered is False
    assert "ConnectError" in result.detail


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_a_connection_with_nothing_configured_says_so(spec, tenant, wire):
    connector = connector_registry.get(spec.name)
    bare = Connection(
        tenant=tenant, connector=spec.name, label="bare", config={}, credentials={}
    )

    result = connector.deliver(bare, event=spec.events[0], payload=dict(PAYLOAD))

    assert result.delivered is False
    assert result.detail.strip(), f"{spec.name} failed without saying why"
    assert not wire.sent, f"{spec.name} made a request with nothing configured"


@pytest.mark.parametrize("spec", ALL_SPECS, ids=SPEC_IDS)
def test_no_connector_puts_a_secret_in_its_result(spec, tenant, wire):
    wire.status["code"] = 401
    connector = connector_registry.get(spec.name)
    connection = _connection(tenant, spec)

    result = connector.deliver(connection, event=spec.events[0], payload=dict(PAYLOAD))

    for secret in connection.credentials.values():
        assert secret not in result.detail, f"{spec.name} leaked {secret}"


def test_one_broken_connector_does_not_stop_the_others(tenant, wire, monkeypatch):
    from gradellm.integrations.registry import notify_connectors

    for name in ("mattermost", "rocketchat", "zulip"):
        Connection.objects.create(
            tenant=tenant,
            connector=name,
            label=name,
            credentials={"webhook_url": "https://hooks.example.com/T/B/x"},
            subscribed_events=["grade.released"],
            is_active=True,
        )

    broken = connector_registry.get("mattermost")
    monkeypatch.setattr(
        type(broken),
        "deliver",
        lambda self, connection, *, event, payload: (_ for _ in ()).throw(
            RuntimeError("the vendor's SDK panicked")
        ),
    )

    delivered = notify_connectors(tenant, event="grade.released", payload=dict(PAYLOAD))

    assert delivered == 2, "a broken connector took the others with it"


def test_a_failure_is_on_the_record_rather_than_swallowed(tenant, wire):
    from gradellm.integrations.models import SyncLog
    from gradellm.integrations.registry import notify_connectors

    wire.status["code"] = 500
    connection = Connection.objects.create(
        tenant=tenant,
        connector="zulip",
        label="Zulip",
        credentials={"webhook_url": "https://hooks.example.com/T/B/x"},
        subscribed_events=["grade.released"],
        is_active=True,
    )

    notify_connectors(tenant, event="grade.released", payload=dict(PAYLOAD))

    log = SyncLog.objects.get(connection=connection)
    assert log.succeeded is False
    assert "500" in log.detail


def test_t041_catalogue_sink_payload_contracts(tenant, wire):
    import base64

    specs_by_name = {spec.name: spec for spec in ALL_SPECS}

    for name, field in (
        ("sns", "Message"),
        ("eventbridge", "Detail"),
        ("pusher", "data"),
    ):
        wire.sent.clear()
        spec = specs_by_name[name]
        result = connector_registry.get(name).deliver(
            _connection(tenant, spec),
            event=spec.events[0],
            payload=dict(PAYLOAD),
        )
        assert result.delivered is True
        body = json.loads(wire.sent[0].content)
        inner = body["Entries"][0][field] if name == "eventbridge" else body[field]
        assert isinstance(inner, str)
        assert json.loads(inner)["run_id"] == PAYLOAD["run_id"]

    wire.sent.clear()
    spec = specs_by_name["pubsub"]
    result = connector_registry.get("pubsub").deliver(
        _connection(tenant, spec),
        event=spec.events[0],
        payload=dict(PAYLOAD),
    )
    assert result.delivered is True
    pubsub_body = json.loads(wire.sent[0].content)
    decoded = json.loads(base64.b64decode(pubsub_body["messages"][0]["data"]).decode("utf-8"))
    assert decoded["run_id"] == PAYLOAD["run_id"]

    wire.sent.clear()
    spec = specs_by_name["dropbox"]
    result = connector_registry.get("dropbox").deliver(
        _connection(tenant, spec),
        event=spec.events[0],
        payload=dict(PAYLOAD),
    )
    assert result.delivered is True
    api_arg = json.loads(wire.sent[0].headers["Dropbox-API-Arg"])
    assert api_arg["mode"] == "overwrite"

    wire.sent.clear()
    spec = specs_by_name["twilio"]
    result = connector_registry.get("twilio").deliver(
        _connection(tenant, spec),
        event=spec.events[0],
        payload=dict(PAYLOAD),
    )
    assert result.delivered is True
    assert wire.sent[0].headers["Authorization"].startswith("Basic ")

    wire.sent.clear()
    spec = specs_by_name["moodle_webservice"]
    conn = _connection(tenant, spec)
    result = connector_registry.get("moodle_webservice").deliver(
        conn,
        event=spec.events[0],
        payload=dict(PAYLOAD),
    )
    assert result.delivered is True
    assert "wstoken=" not in str(wire.sent[0].url)
    moodle_body = json.loads(wire.sent[0].content)
    assert moodle_body["wstoken"] == conn.credentials["token"]


@pytest.mark.parametrize("name", ["ntfy", "gotify", "cloudevents"])
def test_private_delivery_contracts(name, tenant, wire):
    spec = next(s for s in ALL_SPECS if s.name == name)
    connection = _connection(tenant, spec)
    result = connector_registry.get(name).deliver(
        connection, event="run.needs_review", payload=PAYLOAD
    )
    assert result.delivered
    sent = wire.sent[0]
    body = json.loads(sent.content)
    assert "secret-token" not in str(sent.url) + str(body)
    if name == "gotify":
        assert sent.headers["X-Gotify-Key"] == "secret-token"
        assert sent.url.path == "/message" and body["priority"] == 7
    else:
        assert sent.headers["Authorization"] == "Bearer secret-token"
        if name == "ntfy":
            assert body["topic"] == "topic-value" and body["priority"] == 4
        else:
            assert body["specversion"] == "1.0" and body["data"] == PAYLOAD
            assert body["type"] == "org.gradellm.run.needs_review"
            assert sent.headers["Content-Type"] == "application/cloudevents+json"


def test_redirect_is_not_a_delivery_receipt(tenant, wire):
    wire.status["code"] = 307
    spec = next(s for s in ALL_SPECS if s.name == "cloudevents")
    result = connector_registry.get(spec.name).deliver(
        _connection(tenant, spec), event="grade.released", payload=PAYLOAD
    )
    assert not result.delivered
    assert "307" in result.detail
    assert len(wire.sent) == 1


@pytest.mark.parametrize("spec", EXTENSION_SPECS, ids=lambda spec: spec.name)
def test_extension_delivery_respects_subscriptions_and_records_activity(tenant, wire, spec):
    from gradellm.integrations.models import SyncLog
    from gradellm.integrations.registry import notify_connectors

    connection = _connection(tenant, spec)
    connection.subscribed_events = ["run.needs_review"]
    connection.save()
    assert notify_connectors(tenant, event="submission.received", payload=PAYLOAD) == 0
    assert not wire.sent
    assert notify_connectors(tenant, event="run.needs_review", payload=PAYLOAD) == 1
    assert len(wire.sent) == 1
    request = wire.sent[0]
    assert SyncLog.objects.get(connection=connection).succeeded
    if spec.name == "loki":
        assert (
            json.loads(request.content)["streams"][0]["stream"]["event"] == "run.needs_review"
        )
    if spec.name == "todoist":
        assert json.loads(request.content)["priority"] == 4
    if spec.name == "pushover":
        assert b"token=secret-app_token" in request.content
    if spec.name == "pushbullet":
        assert request.headers["Access-Token"] == "secret-token"
    if spec.name == "splunk_hec":
        assert request.headers["Authorization"] == "Splunk secret-token"
    if spec.name == "new_relic_logs":
        assert request.headers["Api-Key"] == "secret-license_key"
    if spec.name in {"tines", "activepieces", "node_red", "pabbly", "windmill"}:
        assert json.loads(request.content)["data"] == PAYLOAD
    connection.is_active = False
    connection.save()
    assert notify_connectors(tenant, event="run.needs_review", payload=PAYLOAD) == 0
    assert len(wire.sent) == 1


@pytest.mark.parametrize(
    "spec", [s for s in EXTENSION_SPECS if s.receipt], ids=lambda spec: spec.name
)
def test_a_success_status_can_still_carry_a_rejection(tenant, wire, spec):
    wire.status["receipt"] = {spec.receipt[0]: 42, "message": "something sensitive"}
    result = connector_registry.get(spec.name).deliver(
        _connection(tenant, spec), event="grade.released", payload=PAYLOAD
    )
    assert not result.delivered
    assert "sensitive" not in result.detail
