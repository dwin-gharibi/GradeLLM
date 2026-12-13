from __future__ import annotations

import json
import socket
from types import SimpleNamespace
from urllib.parse import parse_qs
from uuid import uuid4

import httpx
import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.actions.review import release
from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.integrations import builtin
from gradellm.integrations.base import DeliveryResult, FetchedSubmission, connector_registry
from gradellm.integrations.catalogue_lms import FIXED_GRADEBOOKS
from gradellm.integrations.delivery import GRADEBOOKS, REPOSITORIES
from gradellm.integrations.models import Connection
from gradellm.integrations.registry import notify_connectors
from gradellm.integrations.tasks import poll_connection
from gradellm.scoring.models import Grade
from gradellm.submissions.models import Assignment, Learner, Submission
from gradellm.submissions.services import IncomingFile
from gradellm.tenancy.models import Membership, Role, Tenant

pytestmark = pytest.mark.django_db
COLLECTION = "/api/v1/connections/"


@pytest.fixture
def admin(tenant):
    user = get_user_model().objects.create(username="connector-owner")
    Membership.objects.create(tenant=tenant, user=user, role=Role.ADMIN)
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


@pytest.fixture
def requests_sent(monkeypatch):
    requests = []

    def resolve(host, port, *args, **kwargs):
        address = ("93.184.216.34", port)
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", address)]

    def intercept(self, request, **kwargs):
        requests.append(request)
        if request.url.path == "/fixture-token":
            return httpx.Response(200, request=request, json={"access_token": "fixture-access"})
        return httpx.Response(
            200, request=request, json={"status": 1, "errcode": 0, "code": 0, "failed": 0}
        )

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    monkeypatch.setattr(httpx.Client, "send", intercept)
    return requests


def _setup(spec, assignment):
    credentials = {
        key: "https://hooks.example.org/fixture" if key.endswith("_url") else f"fixture-{key}"
        for key in spec["secret_config"]
    }
    config = {}
    for key in spec["required_config"]:
        if key in credentials:
            continue
        if key == "url" or key.endswith("_url"):
            config[key] = "https://platform.example.org"
        else:
            config[key] = "1001" if key.endswith("_id") else f"example-{key}"
    if spec["is_sink"]:
        config["delivery_assignments"] = [str(assignment.pk)]
    if spec["is_source"]:
        config["auto_evaluate"] = False
    return {
        "connector": spec["name"],
        "label": f"Lifecycle {spec['name']}",
        "config": config,
        "credentials": credentials,
        "assignment_map": {"remote": assignment.slug} if spec["is_source"] else {},
        "subscribed_events": spec["events"] if spec["is_sink"] else [],
    }


@pytest.mark.parametrize("name", ["webhook", "cloudevents"])
def test_receipt_id_is_stable_for_remote_retries(name, assignment, requests_sent):
    connector = connector_registry.get(name)
    spec = {**connector.describe(), "secret_config": connector.secret_config}
    connection = Connection.objects.create(tenant=assignment.tenant, **_setup(spec, assignment))
    submission_id = str(uuid4())
    keys = []
    for attempt in (1, 1, 2):
        result = connector.deliver(
            connection,
            event="submission.received",
            payload={"submission_id": submission_id, "attempt": attempt},
        )
        assert result.delivered
        request = requests_sent[-1]
        if name == "webhook":
            keys.append(request.headers["Idempotency-Key"])
        else:
            keys.append(json.loads(request.content)["id"])
    assert keys[0] == keys[1] != keys[2]


def _fetch(connection, *, since=None):
    connection.sync_state = {"cursor": "next"}
    return [
        FetchedSubmission(
            external_ref="platform:123",
            assignment_ref="remote",
            learner_name="Example learner",
            external_learner_id="42",
            files=[IncomingFile(path="answer.txt", data=b"Example submission")],
            metadata={
                "repository": connection.config.get("repository"),
                "commit": "abc123def",
                **({"attempt": 0} if connection.connector == "moodle" else {}),
            },
        )
    ]


def _gradebook_run(assignment, learner_id, points=8):
    submission = Submission.objects.create(
        tenant=assignment.tenant, assignment=assignment, learner_id=learner_id
    )
    run = EvaluationRun.objects.create(
        tenant=assignment.tenant,
        submission=submission,
        rubric=assignment.default_rubric,
        status=RunStatus.COMPLETED,
    )
    Grade.objects.create(tenant=assignment.tenant, run=run, total_points=points, max_points=10)
    return run


def _sync(admin, path, connection, assignment, monkeypatch):
    results = []

    def enqueue(connection_id):
        assert connection_id == str(connection.pk)
        results.append(poll_connection(connection_id))
        return SimpleNamespace(id="fixture-job")

    monkeypatch.setattr(poll_connection, "delay", enqueue)
    queued = admin.post(path + "sync/")
    assert queued.status_code == 202
    assert queued.json()["task_id"] == "fixture-job"
    assert results[0]["ok"] and results[0]["ingested"] == 1
    connection.refresh_from_db()
    assert connection.sync_state == {"cursor": "next"}
    assert admin.post(path + "sync/").status_code == 202
    assert results[1]["unchanged"] == 1 and results[1]["ingested"] == 0
    submission = Submission.objects.get(tenant=assignment.tenant, assignment=assignment)
    assert submission.source == connection.connector
    assert submission.metadata["connection"] == str(connection.pk)
    return submission


def _dispatch(admin, path, connection, spec, payload, requests_sent, monkeypatch):
    name = spec["name"]
    adapter = connector_registry.get(name)
    event = "run.needs_review" if name in REPOSITORIES else spec["events"][0]
    assert event in spec["events"]
    observed = []

    def deliver(destination, *, event, payload):
        observed.append((destination.pk, event, payload))
        return DeliveryResult(True)

    if name not in builtin.installed:
        monkeypatch.setattr(adapter, "deliver", deliver)

    def notify(data):
        return notify_connectors(connection.tenant, event=event, payload=data)

    assert notify({"assignment_id": str(uuid4())}) == 0
    assert notify(payload) == 1
    if name in builtin.installed:
        assert len(requests_sent) == 1
        assert requests_sent[0].method in {"POST", "PUT", "PATCH"}
        assert requests_sent[0].url.host
    else:
        assert len(observed) == 1
        destination, actual_event, sent = observed[0]
        assert (destination, actual_event) == (connection.pk, event)
        if name in REPOSITORIES:
            assert sent["commit"] == "abc123def"
        elif name in {"google_classroom", "juniora"}:
            assert sent["external_submission_id"] == "123"
        elif name in GRADEBOOKS:
            assert sent["external_learner_id"] == "42"
            if name == "moodle":
                assert sent["external_attempt"] == 0
        elif name == "lti_ags":
            assert sent["external_learner_id"] == "mapped-user"
            assert sent["points"] == 8
        else:
            assert sent == payload
    updated = admin.patch(path, {"subscribed_events": []}, format="json")
    assert updated.status_code == 200
    assert updated.json()["health"]["outbound_ok"] == 1
    assert notify(payload) == 0


@pytest.mark.parametrize("name", sorted(connector_registry.names()))
def test_workspace_connector_lifecycle(name, admin, assignment, requests_sent, monkeypatch):
    catalogue = admin.get("/api/v1/connectors/").json()["connectors"]
    spec = next(row for row in catalogue if row["name"] == name)
    assert spec["is_source"] or spec["is_sink"]
    if name == "telegram":
        assert "webhook_secret" in spec["secret_config"]
    if name == "lti_ags":
        assert "key_id" in spec["secret_config"]
    body = _setup(spec, assignment)
    if name == "lti_ags" or name in FIXED_GRADEBOOKS:
        learner = Learner.objects.create(tenant=assignment.tenant, display_name="Test learner")
        if name == "lti_ags":
            body["config"]["learner_map"] = {str(learner.pk): "mapped-user"}
        else:
            assert "delivery_learner_id" in spec["required_config"]
            body["config"]["delivery_learner_id"] = str(learner.pk)
    response = admin.post(COLLECTION, body, format="json")
    assert response.status_code == 201, response.content
    saved = response.json()
    assert saved["capabilities"]["missing_config"] == []
    assert saved["credential_keys"] == sorted(body["credentials"])
    for value in body["credentials"].values():
        assert value not in response.content.decode()

    connection = Connection.objects.get(tenant=assignment.tenant, pk=saved["id"])
    path = f"{COLLECTION}{connection.pk}/"
    unsupported = "invalid.event" if spec["is_sink"] else "grade.released"
    bad = admin.patch(path, {"subscribed_events": [unsupported]}, format="json")
    assert bad.status_code == 400
    assert "subscribed_events" in bad.json()

    adapter = connector_registry.get(name)
    if spec["is_source"]:
        monkeypatch.setattr(adapter, "fetch", _fetch)
        if name == "telegram_bot":
            monkeypatch.setattr(adapter, "check", lambda connection: {"id": "123"})

    probe = admin.post(path + "test/").json()
    assert probe["ok"], probe
    assert not requests_sent
    if spec["is_source"] and name != "telegram_bot":
        assert probe["stage"] == "fetch"
        assert probe["mapped"] == 1 and probe["unchanged"] == 0
    else:
        assert probe["stage"] == "config"
    connection.refresh_from_db()
    assert not connection.sync_state
    assert not Submission.objects.filter(assignment=assignment).exists()

    payload = {
        "assignment_id": str(assignment.pk),
        "points": 87.5,
        "max_points": 100,
        "letter": "B+",
        "confidence": 0.85,
        "learner": "Example learner",
    }
    assert admin.patch(path, {"is_active": False}, format="json").status_code == 200
    assert admin.post(path + "sync/").status_code == 409
    if spec["is_sink"]:
        assert (
            notify_connectors(assignment.tenant, event=spec["events"][0], payload=payload) == 0
        )
    assert admin.patch(path, {"is_active": True}, format="json").status_code == 200
    if spec["is_source"]:
        submission = _sync(admin, path, connection, assignment, monkeypatch)
        payload["submission_id"] = str(submission.pk)
    else:
        assert admin.post(path + "sync/").status_code == 400
    if name == "lti_ags" or name in FIXED_GRADEBOOKS:
        run = _gradebook_run(assignment, learner.pk)
        if name in FIXED_GRADEBOOKS:
            other = Learner.objects.create(tenant=assignment.tenant, display_name="Unmapped")
            unmapped = _gradebook_run(assignment, other.pk)
            Grade.objects.filter(run=unmapped).update(released_at=timezone.now())
            for candidate in (run, unmapped):
                assert (
                    notify_connectors(
                        assignment.tenant,
                        event="grade.released",
                        payload={"run_id": str(candidate.pk), "learner_id": str(learner.pk)},
                    )
                    == 0
                )
            assert not requests_sent
        Grade.objects.filter(run=run).update(released_at=timezone.now())
        payload["run_id"] = str(run.id)
    if spec["is_sink"]:
        _dispatch(admin, path, connection, spec, payload, requests_sent, monkeypatch)
    assert admin.delete(path).status_code == 204
    assert not Connection.objects.filter(pk=connection.pk).exists()


@pytest.fixture
def sakai_spec(admin):
    catalogue = admin.get("/api/v1/connectors/").json()["connectors"]
    return next(row for row in catalogue if row["name"] == "sakai")


def test_fixed_gradebook_requires_one_local_learner_and_assignment(
    admin, tenant, assignment, learner, sakai_spec, requests_sent
):
    foreign = Tenant.objects.create(name="Other workspace", slug="other-workspace")
    outsider = Learner.objects.create(tenant=foreign, display_name="Elsewhere")
    second = Assignment.objects.create(tenant=tenant, slug="second", title="Another task")
    body = _setup(sakai_spec, assignment)
    body["config"]["delivery_learner_id"] = str(learner.pk)
    for change in (
        {"delivery_assignments": []},
        {"delivery_assignments": [str(assignment.pk), str(second.pk)]},
        {"delivery_learner_id": "invalid"},
        {"delivery_learner_id": [str(learner.pk)]},
        {"delivery_learner_id": str(outsider.pk)},
        {"delivery_learner_id": str(uuid4())},
    ):
        invalid = {**body, "config": {**body["config"], **change}}
        response = admin.post(COLLECTION, invalid, format="json")
        assert response.status_code == 400 and "config" in response.json()
    saved = admin.post(COLLECTION, body, format="json").json()
    assert saved["config"]["delivery_learner_id"] == str(learner.pk)
    path = f"{COLLECTION}{saved['id']}/"
    change = {"config": {"delivery_learner_id": str(outsider.pk)}}
    assert admin.patch(path, change, format="json").status_code == 400
    instructor = get_user_model().objects.create(username="analytics-only")
    Membership.objects.create(tenant=tenant, user=instructor, role=Role.INSTRUCTOR)
    admin.force_authenticate(instructor)
    assert "delivery_learner_id" not in admin.get(path).json()["config"]
    assert not requests_sent


def test_two_learners_release_only_to_their_own_gradebook_accounts(
    admin,
    tenant,
    assignment,
    learner,
    sakai_spec,
    requests_sent,
    django_capture_on_commit_callbacks,
):
    other = Learner.objects.create(tenant=tenant, display_name="Another learner")
    for person, student_id in ((learner, "account-a"), (other, "account-b")):
        body = _setup(sakai_spec, assignment)
        body["label"] = student_id
        body["config"].update(delivery_learner_id=str(person.pk), student_id=student_id)
        response = admin.post(COLLECTION, body, format="json")
        assert response.status_code == 201, response.content

    first = _gradebook_run(assignment, learner.pk, points=9)
    second = _gradebook_run(assignment, other.pk, points=4)
    with django_capture_on_commit_callbacks(execute=True):
        release(run=first, actor=None, reason="Private review note")
        release(run=second, actor=None, reason="Private review note")
        assert not requests_sent
    assert [json.loads(request.content) for request in requests_sent] == [
        {"studentId": "account-a", "points": 9, "comment": ""},
        {"studentId": "account-b", "points": 4, "comment": ""},
    ]

    requests_sent.clear()
    payload = {"assignment_id": str(assignment.pk), "learner_id": str(other.pk), "points": 99}
    assert notify_connectors(tenant, event="grade.released", payload=payload) == 0
    payload["run_id"] = str(first.pk)
    assert notify_connectors(tenant, event="grade.released", payload=payload) == 1
    assert json.loads(requests_sent[0].content) == {
        "studentId": "account-a",
        "points": 9,
        "comment": "",
    }

    requests_sent.clear()
    destination = Connection.objects.get(tenant=tenant, label="account-a")
    config = destination.config
    for legacy in (
        {key: value for key, value in config.items() if key != "delivery_learner_id"},
        {**config, "delivery_assignments": []},
        {**config, "delivery_assignments": [str(assignment.pk), str(uuid4())]},
    ):
        Connection.objects.filter(pk=destination.pk).update(config=legacy)
        probe = admin.post(f"{COLLECTION}{destination.pk}/test/").json()
        assert not probe["ok"] and probe["stage"] == "config"
        assert notify_connectors(tenant, event="grade.released", payload=payload) == 0
    assert not requests_sent


@pytest.mark.parametrize("name", ["canvas", "moodle"])
def test_assignment_required_in_config_before_import(name, admin, tenant, requests_sent):
    config = {"base_url": "https://platform.example.org", "course_id": "1001"}
    body = {"connector": name, "label": "Incomplete", "config": config}
    for request in (
        body,
        {**body, "config": {**config, "assignment_id": " "}},
        {**body, "credentials": {"assignment_id": "wrong-store"}},
    ):
        response = admin.post(COLLECTION, request, format="json")
        assert response.status_code == 400
        assert "assignment_id" in str(response.json()["config"])
    connection = Connection.objects.create(tenant=tenant, **body)
    probe = admin.post(f"{COLLECTION}{connection.pk}/test/").json()
    assert not probe["ok"] and "assignment_id" in probe["detail"]
    result = poll_connection(str(connection.pk))
    assert not result["ok"]
    connection.refresh_from_db()
    assert connection.last_synced_at is None
    assert "assignment_id" in connection.last_error
    assert not requests_sent


@pytest.mark.parametrize("name", ["google_drive", "google_classroom"])
def test_google_probe_uses_oauth_client_from_catalogue(name, admin, assignment, monkeypatch):
    requests = []

    def intercept(self, request, **kwargs):
        requests.append(request)
        receipt = {"access_token": "renewed-fixture"} if request.method == "POST" else {}
        return httpx.Response(200, request=request, json=receipt)

    monkeypatch.setattr(httpx.Client, "send", intercept)
    catalogue = admin.get("/api/v1/connectors/").json()["connectors"]
    spec = next(row for row in catalogue if row["name"] == name)
    body = _setup(spec, assignment)
    del body["credentials"]["access_token"]
    response = admin.post(COLLECTION, body, format="json")
    assert response.status_code == 201
    path = f"{COLLECTION}{response.json()['id']}/"
    assert admin.post(path + "test/").json()["ok"]
    refresh, listing = requests
    assert refresh.url.host == "oauth2.googleapis.com"
    form = parse_qs(refresh.content.decode())
    assert form["client_id"] == ["fixture-client_id"]
    assert form["refresh_token"] == ["fixture-refresh_token"]
    assert listing.headers["Authorization"] == "Bearer renewed-fixture"
    assert "access_token" not in admin.get(path).json()["credential_keys"]


@pytest.fixture
def lti_body(assignment, learner):
    return {
        "connector": "lti_ags",
        "label": "Inventory gradebook",
        "subscribed_events": ["grade.released"],
        "config": {
            "delivery_assignments": [str(assignment.pk)],
            "learner_map": {str(learner.pk): "lti-subject-7"},
            "client_id": "fixture-client",
            "token_url": "https://platform.example.org/fixture-token",
            "lineitem_url": "https://platform.example.org/lineitems/7?resource=course",
        },
        "credentials": {"private_key": "fixture-signing-key", "key_id": "fixture-id"},
    }


def test_lti_rejects_ambiguous_scopes_and_rosters(
    admin, tenant, learner, lti_body, requests_sent
):
    other = Tenant.objects.create(name="Other workspace", slug="another-workspace")
    foreign = Learner.objects.create(tenant=other, display_name="Elsewhere")
    second = Learner.objects.create(tenant=tenant, display_name="Another")
    for change in (
        {"delivery_assignments": []},
        {"learner_map": []},
        {"learner_map": {}},
        {"learner_map": {"invalid": "a"}},
        {"learner_map": {str(foreign.pk): "a"}},
        {"learner_map": {str(learner.pk): " "}},
        {"learner_map": {str(learner.pk): "a", str(second.pk): "a"}},
    ):
        body = {**lti_body, "config": {**lti_body["config"], **change}}
        response = admin.post(COLLECTION, body, format="json")
        assert response.status_code == 400
        assert "config" in response.json()
    assert not requests_sent
    assert not Connection.objects.filter(tenant=tenant).exists()


def test_lti_release_routes_to_explicit_account_only(
    admin,
    tenant,
    assignment,
    learner,
    lti_body,
    requests_sent,
    monkeypatch,
    django_capture_on_commit_callbacks,
):
    def encode(claims, key, *, algorithm, headers):
        assert claims["iss"] == "fixture-client"
        assert headers["kid"] == "fixture-id"
        assert algorithm == "RS256"
        return "fixture-assertion"

    monkeypatch.setattr("jwt.encode", encode)
    response = admin.post(COLLECTION, lti_body, format="json")
    assert response.status_code == 201
    saved = response.json()
    assert saved["config"]["learner_map"] == lti_body["config"]["learner_map"]
    path = f"{COLLECTION}{saved['id']}/"
    assert admin.post(path + "test/").json()["ok"]
    assert admin.patch(path, {"config": {"learner_map": {}}}, format="json").status_code == 400
    other = Learner.objects.create(tenant=tenant, display_name="Unmapped")
    run = _gradebook_run(assignment, learner.id)
    unmapped = _gradebook_run(assignment, other.id)
    Grade.objects.filter(run=unmapped).update(released_at=timezone.now())
    for candidate in (run, unmapped):
        assert (
            notify_connectors(
                tenant,
                event="grade.released",
                payload={"run_id": str(candidate.pk), "external_learner_id": "untrusted"},
            )
            == 0
        )
    with django_capture_on_commit_callbacks(execute=True):
        release(run=run, actor=None, reason="Private review note")
        assert not requests_sent
    token, score = requests_sent
    assert parse_qs(token.content.decode())["client_assertion"] == ["fixture-assertion"]
    assert score.url.path == "/lineitems/7/scores"
    assert score.url.params["resource"] == "course"
    assert score.headers["Authorization"] == "Bearer fixture-access"
    body = json.loads(score.content)
    assert body["userId"] == "lti-subject-7"
    assert body["scoreGiven"] == 8 and body["scoreMaximum"] == 10
    assert "Private review note" not in score.content.decode()

    instructor = get_user_model().objects.create(username="analytics-only")
    Membership.objects.create(tenant=tenant, user=instructor, role=Role.INSTRUCTOR)
    admin.force_authenticate(instructor)
    assert "learner_map" not in admin.get(path).json()["config"]
