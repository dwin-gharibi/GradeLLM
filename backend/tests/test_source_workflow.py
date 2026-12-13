from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from rest_framework.test import APIClient

from gradellm.core.hashing import hash_bytes, stable_hash
from gradellm.integrations.base import FetchedSubmission, connector_registry
from gradellm.integrations.delivery import sign_origin
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.tasks import poll_connection, process_fetched
from gradellm.submissions.models import Assignment, Submission
from gradellm.submissions.services import IncomingFile
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant):
    _, raw = issue_api_key(tenant=tenant, name="source-admin", scopes=["*"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return client


@pytest.fixture
def source(tenant, assignment):
    return Connection.objects.create(
        tenant=tenant,
        connector="telegram",
        label="Studio",
        credentials={"bot_token": "test-token-value"},
        assignment_map={"42": assignment.slug},
        config={"auto_evaluate": False},
        sync_state={"offset": 5},
    )


def row(ref="42", data=b"x = 1\n"):
    return FetchedSubmission(
        external_ref="shared:81",
        external_learner_id="student",
        assignment_ref=ref,
        files=[IncomingFile(path="main.py", data=data)],
        metadata={"connection": "untrusted", "origin_learner_id": "wrong"},
    )


def fetching(monkeypatch, rows):
    def fetch(connection, *, since):
        connection.sync_state["offset"] = 15
        connection.save(update_fields=["sync_state", "updated_at"])
        return rows

    monkeypatch.setattr(connector_registry.get("telegram"), "fetch", fetch)


def test_probe_reports_routing_without_consuming_updates(api, source, monkeypatch):
    path = f"/api/v1/connections/{source.pk}/test/"
    fetching(monkeypatch, [row(" 42 "), row("43")])
    probe = api.post(path).json()
    assert probe["mapped"] == 1 and probe["unchanged"] == 0
    assert probe["unmapped"] == 1 and probe["unmapped_refs"] == ["43"]
    assert not Submission.objects.exists()
    source.refresh_from_db()
    assert source.sync_state == {"offset": 5}
    result = poll_connection(str(source.pk))
    assert result["ingested"] == 1 and result["unmapped"] == 1
    source.refresh_from_db()
    assert source.sync_state == {"offset": 15}
    probe = api.post(path).json()
    assert probe["mapped"] == probe["unchanged"] == 1
    submission = Submission.objects.get()
    assert submission.metadata["connection"] == str(source.pk)
    assert submission.metadata["origin_learner_id"] == "student"
    assert submission.metadata["origin_assignment_ref"] == "42"
    assert submission.metadata["origin_signature"] == sign_origin(submission, source)


def test_repeated_poll_does_not_replace_assets_or_dispatch_twice(source, monkeypatch):
    from gradellm.evaluation import services

    source.config["auto_evaluate"] = True
    source.save()
    calls = []
    monkeypatch.setattr(services, "create_run", lambda **kw: calls.append(kw))
    fetching(monkeypatch, [row(), row()])
    assert poll_connection(str(source.pk))["ingested"] == 1
    asset = Submission.objects.get().assets.get()
    assert poll_connection(str(source.pk))["unchanged"] == 2
    assert Submission.objects.get().assets.get().pk == asset.pk
    assert len(calls) == 1
    fetching(monkeypatch, [row(data=b"x = 2\n")])
    assert poll_connection(str(source.pk))["ingested"] == 1
    assert len(calls) == 2
    assert Submission.objects.get().attempt == 2


def test_identical_canvas_files_track_attempt_and_provider_time(source):
    source.connector = "canvas"
    source.save()
    fetched = row()
    fetched.metadata = {"attempt": 1, "workflow_state": "submitted"}
    fetched.submitted_at = datetime(2026, 1, 1, tzinfo=UTC)
    [first] = process_fetched(source, [fetched]).imported
    original_asset = first.assets.get().pk

    first.metadata["source_fingerprint"] = stable_hash(
        [[("main.py", hash_bytes(b"x = 1\n"))], "student", ""]
    )
    first.metadata["origin_signature"] = sign_origin(first, source)
    first.save(update_fields=["metadata"])
    fetched.metadata = {"attempt": "1", "workflow_state": "graded", "late": True}
    fetched.submitted_at = fetched.submitted_at.astimezone(timezone(timedelta(hours=3)))
    assert process_fetched(source, [fetched]).unchanged == 1
    assert first.assets.get().pk == original_asset

    fetched.metadata["attempt"] = 2
    assert process_fetched(source, [fetched], preview=True).unchanged == 0
    assert first.assets.get().pk == original_asset
    [second] = process_fetched(source, [fetched]).imported
    assert second.attempt == second.metadata["attempt"] == 2
    assert process_fetched(source, [fetched]).unchanged == 1
    fetched.submitted_at += timedelta(minutes=10)
    [third] = process_fetched(source, [fetched]).imported
    assert third.attempt == 3
    assert third.submitted_at == fetched.submitted_at
    assert process_fetched(source, [fetched]).unchanged == 1
    assert not third.runs.exists()


def _turn_in(timestamp):
    return {"stateHistory": {"state": "TURNED_IN", "stateTimestamp": timestamp}}


@pytest.fixture
def classroom(source, monkeypatch):
    source.connector = "google_classroom"
    source.config.update(course_id="1", coursework_id="42")
    source.save()
    entry = {
        "id": "81",
        "userId": "student",
        "state": "TURNED_IN",
        "updateTime": "2026-01-02T12:00:00Z",
        "assignmentSubmission": {
            "attachments": [{"driveFile": {"id": "f1", "title": "main.py"}}]
        },
    }

    def intercept(self, request, **kwargs):
        if request.url.path.endswith("/studentSubmissions"):
            return httpx.Response(200, request=request, json={"studentSubmissions": [entry]})
        assert request.url.path.endswith("/files/f1")
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, request=request, content=b"x = 1\n")
        return httpx.Response(200, request=request, json={"mimeType": "text/plain"})

    monkeypatch.setattr(httpx.Client, "send", intercept)
    return entry


@pytest.mark.parametrize("with_history", [True, False])
def test_classroom_grade_changes_do_not_restart_grading(
    source, classroom, with_history, monkeypatch
):
    from gradellm.evaluation import services

    runs = []
    monkeypatch.setattr(services, "create_run", lambda **kw: runs.append(kw))
    source.config["auto_evaluate"] = True
    source.save()
    if with_history:
        classroom["submissionHistory"] = [
            _turn_in("2026-01-02T11:00:00Z"),
            _turn_in("2026-01-01T10:00:00Z"),
        ]
    assert poll_connection(str(source.pk))["ingested"] == 1
    submission = Submission.objects.get()
    asset = submission.assets.get().pk
    classroom.update(updateTime="2026-01-02T13:00:00Z", assignedGrade=8, draftGrade=8)
    if with_history:
        classroom["submissionHistory"].append(
            {"gradeHistory": {"gradeTimestamp": classroom["updateTime"]}}
        )
    assert poll_connection(str(source.pk))["unchanged"] == 1
    assert submission.assets.get().pk == asset
    assert len(runs) == 1
    if with_history:
        assert submission.submitted_at == datetime(2026, 1, 2, 11, tzinfo=UTC)
        classroom["submissionHistory"].append(_turn_in("2026-01-03T10:00:00Z"))
        assert poll_connection(str(source.pk))["ingested"] == 1
        assert len(runs) == 2


@pytest.mark.parametrize("content_only", [True, False])
def test_classroom_legacy_receipts_ignore_grade_changes_but_detect_new_turn_ins(
    source, classroom, content_only
):
    connector = connector_registry.get("google_classroom")
    [fetched] = connector.fetch(source)
    fetched.submitted_at = datetime(2026, 1, 2, 12, tzinfo=UTC)
    [prior] = process_fetched(source, [fetched]).imported
    content = stable_hash([[("main.py", hash_bytes(b"x = 1\n"))], "student", ""])
    timestamped = stable_hash([content, {"submitted_at": prior.submitted_at}])
    prior.metadata["source_fingerprint"] = content if content_only else timestamped
    prior.metadata["origin_signature"] = sign_origin(prior, source)
    prior.save(update_fields=["metadata"])
    classroom["updateTime"] = "2026-01-02T13:00:00Z"
    assert process_fetched(source, connector.fetch(source)).unchanged == 1
    classroom["submissionHistory"] = [_turn_in("2026-01-02T11:00:00Z")]
    assert process_fetched(source, connector.fetch(source), preview=True).unchanged == 1
    assert process_fetched(source, connector.fetch(source)).unchanged == 1
    classroom["submissionHistory"].append(_turn_in("2026-01-03T10:00:00Z"))
    [later] = process_fetched(source, connector.fetch(source)).imported
    assert later.attempt == 2
    assert process_fetched(source, connector.fetch(source)).unchanged == 1


def _attachment_listing(provider):
    names = ("first.py", "second.py")
    if provider == "brightspace":
        descriptors = [{"FileId": name, "FileName": name} for name in names]
        return [{"Submissions": [{"Id": 81, "Files": descriptors}]}]
    if provider == "google_classroom":
        attachments = [{"driveFile": {"id": name, "title": name}} for name in names]
        attachments.append({"link": {"url": "https://example.org/resource"}})
        entry = {
            "id": "81",
            "userId": "78",
            "assignmentSubmission": {"attachments": attachments},
        }
        return {"studentSubmissions": [entry]}
    files = [
        {"filename": name, "url": f"https://school.example/files/{name}?key=private-query"}
        for name in names
    ]
    if provider == "moodle":
        area = {"files": [{"filename": f["filename"], "fileurl": f["url"]} for f in files]}
        entry = {"id": 81, "userid": 78, "attemptnumber": 0, "plugins": [{"fileareas": [area]}]}
        return {"assignments": [{"submissions": [entry]}]}
    if provider == "juniora":
        entry = {"id": 81, "assignment_id": 42, "student": {"id": 78}, "attachments": files}
        return {"results": [entry]}
    if provider == "schoology":
        entry = {"revision_id": 81, "uid": 78, "attachments": {"files": {"file": files}}}
        return {"revision": [entry]}
    return [
        {
            "id": 81,
            "user_id": 78,
            "attachments": files,
            "submitted_at": "2026-01-01T00:00:00Z",
        }
    ]


@pytest.mark.parametrize(
    ("provider", "failure"),
    [
        ("brightspace", "file"),
        ("canvas", "file"),
        ("juniora", "file"),
        ("moodle", "file"),
        ("google_classroom", "metadata"),
        ("google_classroom", "file"),
        ("schoology", "file"),
    ],
)
@pytest.mark.parametrize("status", [302, 503, 206])
def test_incomplete_lms_download_preserves_cursor_and_retries_whole_submission(
    source, provider, failure, status, monkeypatch
):
    from gradellm.evaluation import services
    from gradellm.integrations import egress

    source.connector = provider
    source.config = {
        "base_url": "https://school.example",
        "course_id": "1",
        "assignment_id": "42",
        "coursework_id": "42",
        "org_unit_id": "1",
        "folder_id": "42",
        "section_id": "1",
        "grade_item_id": "42",
    }
    source.save()
    runs = []
    monkeypatch.setattr(services, "create_run", lambda **kw: runs.append(kw))
    monkeypatch.setattr(egress, "_addresses", lambda host, port: ["93.184.216.34"])

    def intercept(self, request, **kwargs):
        if request.url.path == "/d2l/api/time":
            return httpx.Response(200, request=request, json=1767225600000)
        if "/files/" not in request.url.path:
            return httpx.Response(200, request=request, json=_attachment_listing(provider))
        stage = "metadata" if "fields" in request.url.params else "file"
        code = status if request.url.path.endswith("second.py") and stage == failure else 200
        if stage == "metadata":
            return httpx.Response(code, request=request, json={"mimeType": "text/plain"})
        return httpx.Response(code, request=request, content=b"solution")

    monkeypatch.setattr(httpx.Client, "send", intercept)
    result = poll_connection(str(source.pk))
    assert not result["ok"] and result["ingested"] == 0
    source.refresh_from_db()
    assert source.last_synced_at is None and source.sync_state == {"offset": 5}
    assert "private-query" not in source.last_error
    assert not Submission.objects.exists() and not runs

    status = 200
    assert poll_connection(str(source.pk))["ingested"] == 1
    paths = Submission.objects.get().assets.values_list("path", flat=True)
    assert set(paths) == {"first.py", "second.py"}
    assert poll_connection(str(source.pk))["ingested"] == 0
    assert len(runs) == 1


def test_telegram_replay_has_no_poll_clock_in_receipt(source):
    connector = connector_registry.get("telegram")
    message = {"message_id": 81, "text": "my work", "from": {"id": 42}}
    source.config["default_assignment"] = "42"

    def fetch():
        return connector._to_submission(None, "", source, message)

    [submission] = process_fetched(source, [fetch()]).imported
    assert submission.submitted_at
    assert process_fetched(source, [fetch()]).unchanged == 1


def test_unconfigured_or_broken_routes_keep_provider_cursor(source, monkeypatch):
    fetching(monkeypatch, [row()])
    for mapping in ({}, {"42": "deleted"}):
        source.assignment_map = mapping
        source.save()
        assert not poll_connection(str(source.pk))["ok"]
        source.refresh_from_db()
        assert source.last_synced_at is None and source.sync_state == {"offset": 5}
        assert "assignment" in source.last_error
    assert not Submission.objects.exists()


def test_identical_refs_are_isolated_by_connection(source, monkeypatch):
    fetching(monkeypatch, [row()])
    second = Connection.objects.create(
        tenant=source.tenant,
        connector=source.connector,
        label="Second class",
        assignment_map=source.assignment_map,
        config=source.config,
    )
    for connection in (source, second):
        assert poll_connection(str(connection.pk))["ingested"] == 1
        assert poll_connection(str(connection.pk))["unchanged"] == 1
    assert {s.metadata["connection"] for s in Submission.objects.all()} == {
        str(source.pk),
        str(second.pk),
    }


def test_assignment_settings_are_tenant_scoped(api, source, assignment):
    other = Tenant.objects.create(slug="other-campus", name="Another campus")
    foreign = Assignment.objects.create(tenant=other, slug="foreign", title="Foreign")
    path = f"/api/v1/connections/{source.pk}/"
    for value in (str(assignment.pk), None, [""], [123], ["missing"], [str(foreign.pk)]):
        response = api.patch(path, {"config": {"delivery_assignments": value}}, format="json")
        assert response.status_code == 400, response.content
    for value in ([], {"": assignment.slug}, {"x": foreign.slug}, {"x": str(foreign.pk)}):
        assert api.patch(path, {"assignment_map": value}, format="json").status_code == 400
    payload = {
        "assignment_map": {" 42 ": str(assignment.pk)},
        "config": {
            "delivery_assignments": [str(assignment.pk)],
            "default_assignment": str(assignment.pk),
        },
    }
    saved = api.patch(path, payload, format="json")
    assert saved.status_code == 200, saved.content
    assert saved.json()["config"]["default_assignment"] == assignment.slug
    assert saved.json()["assignment_map"] == {"42": assignment.slug}
    cleared = api.patch(path, {"config": {"delivery_assignments": []}}, format="json")
    assert cleared.json()["config"]["delivery_assignments"] == []


def test_health_splits_imports_and_deliveries(api, source):
    for direction, succeeded in (("inbound", True), ("outbound", False)):
        SyncLog.objects.create(
            tenant=source.tenant, connection=source, direction=direction, succeeded=succeeded
        )
    health = api.get(f"/api/v1/connections/{source.pk}/").json()["health"]
    assert health["inbound_ok"] == health["outbound_failed"] == 1
    assert health["inbound_failed"] == health["outbound_ok"] == 0
    assert health["syncs_ok"] == health["syncs_failed"] == 1
