from __future__ import annotations

import io
import json
import os
import zipfile
from contextlib import ExitStack, closing
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import boto3
import pytest
from botocore.config import Config
from django.core.files.storage import storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from langchain_core.messages import AIMessage
from rest_framework.test import APIClient

from gradellm.agents import register_all
from gradellm.agents.judge import LangGraphJudge
from gradellm.agents.workspaces import AgentWorkspaces
from gradellm.configuration.services import save_configuration
from gradellm.core.hashing import hash_bytes
from gradellm.evidence.models import Evidence
from gradellm.exports.models import ExportJob
from gradellm.graders.models import GraderProfile
from gradellm.judges.base import judge_registry
from gradellm.rubrics.models import Criterion, Rubric
from gradellm.submissions.models import Asset, Assignment, Learner, Submission
from gradellm.submissions.storage import INLINE_TEXT_LIMIT, read_asset_bytes, storage_key_for
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key
from tests.test_agents import ScriptedChatModel

pytestmark = [
    pytest.mark.live,
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(
        os.getenv("GRADELLM_LIVE_MINIO") != "1",
        reason="Set GRADELLM_LIVE_MINIO=1 and provide a private MinIO test bucket.",
    ),
]


@pytest.fixture
def tenant():
    return Tenant.objects.create(slug=f"minio-{uuid4().hex}", name="Storage pilot")


@pytest.fixture
def minio(tenant, settings, monkeypatch):
    for name in (
        "AWS_S3_ENDPOINT_URL",
        "AWS_STORAGE_BUCKET_NAME",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
    ):
        if not os.getenv(name):
            pytest.fail(f"Live MinIO testing requires {name}.")

    prefix = f"gradellm-tests/{tenant.slug}"
    bucket = os.environ["AWS_STORAGE_BUCKET_NAME"]
    endpoint = os.environ["AWS_S3_ENDPOINT_URL"]
    region = os.getenv("AWS_S3_REGION_NAME", "us-east-1")
    storage = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "endpoint_url": endpoint,
            "bucket_name": bucket,
            "location": prefix,
            "region_name": region,
            "addressing_style": "path",
            "signature_version": "s3v4",
            "default_acl": None,
            "querystring_auth": True,
            "file_overwrite": False,
        },
    }
    with (
        override_settings(STORAGES={**settings.STORAGES, "default": storage}),
        ExitStack() as stack,
    ):
        client = boto3.Session().client(
            "s3",
            endpoint_url=endpoint,
            region_name=region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )
        stack.callback(client.close)
        backend = storages["default"]
        save = backend.save

        def tracked_save(*args, **kwargs):
            key = save(*args, **kwargs)
            stack.callback(client.delete_object, Bucket=bucket, Key=f"{prefix}/{key}")
            return key

        def read(key):
            response = client.get_object(Bucket=bucket, Key=f"{prefix}/{key}")
            with closing(response["Body"]) as body:
                return body.read()

        monkeypatch.setattr(backend, "save", tracked_save)
        yield read


class MeasurementReader(ScriptedChatModel):
    def _reply(self, role, turn):
        if role != "orchestrator":
            return super()._reply(role, turn)
        if turn:
            return AIMessage(content="The first line identifies the observation and its units.")
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "read-observation",
                    "name": "read_file",
                    "args": {"file_path": "/README.md", "limit": 2},
                }
            ],
        )


@pytest.fixture
def reviewer(tenant, settings, monkeypatch):
    register_all()
    model = MeasurementReader(
        plan={"questions": ["Are units specified?"], "specialists": []},
        verdicts=[
            json.dumps(
                {
                    "score": 10,
                    "confidence": 0.95,
                    "reasoning": "The observation in README.md uses metres.",
                    "strengths": ["Distance includes a unit."],
                    "weaknesses": [],
                    "suggestions": [],
                    "citations": [],
                }
            )
        ],
    )
    judge = LangGraphJudge(llm=model, checkpointer="memory")
    judge.name = "minio-offline"
    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "local",
        "LANGGRAPH_JUDGES": [judge.name],
        "DEFAULT_JUDGES": ["heuristic"],
        "AGENTIC_JUDGES": [],
    }
    lead = GraderProfile.objects.create(
        tenant=tenant,
        slug="measurement-reader",
        title="Measurement reader",
        brief="Read the observation in README.md and report its unit.",
        skills=["read"],
        tool_allowlist=["read_file"],
        sandbox_mode="isolated",
        harness="focused",
    )
    save_configuration(
        tenant,
        {
            "sandbox": {"allow_unisolated": True},
            "agents": {"enabled": True, "lead_profile": lead.slug, "max_reflections": 0},
        },
    )
    copies = []
    for_reviewer = AgentWorkspaces.for_reviewer

    def trace_copy(workspaces, name, mode, profile_id=""):
        parent = workspaces.shared.session
        before = parent.read_file("README.md")
        parent.write_file("README.md", "A change in the shared workspace")
        backend = for_reviewer(workspaces, name, mode, profile_id)
        copies.append((name, mode, before, parent, backend.session))
        return backend

    monkeypatch.setattr(AgentWorkspaces, "for_reviewer", trace_copy)
    judge_registry.register(judge.name, judge, version=judge.version)
    try:
        yield copies
    finally:
        judge_registry.unregister(judge.name)


def _api(tenant):
    _, raw = issue_api_key(tenant=tenant, name="storage-pilot", scopes=["*"])
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return api


@pytest.mark.skipif(
    not os.getenv("GRADELLM_TEST_SOURCE_ENDPOINT"),
    reason="Provide a second, read-only intake account and prepared source bucket.",
)
def test_minio_source_to_grade_and_signed_archive(tenant, minio, settings):
    api = _api(tenant)
    endpoint = os.environ["GRADELLM_TEST_SOURCE_ENDPOINT"]
    source = urlsplit(endpoint)
    settings.GRADELLM = {
        **settings.GRADELLM,
        "EGRESS": {
            "ALLOW_HOSTS": [source.hostname],
            "ALLOW_HTTP": source.scheme == "http",
            "PORTS": [source.port or (443 if source.scheme == "https" else 80)],
        },
    }
    rubric = Rubric.objects.create(
        tenant=tenant, slug="lab", title="Lab report", total_points=10
    )
    Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="units",
        title="Units",
        weight=10,
        description="Report a distance in metres and time in minutes.",
        modality_weights={"judge": 1},
    )
    rubric.refresh_fingerprint()
    assignment = Assignment.objects.create(
        tenant=tenant, slug="lab", title="Measurements", default_rubric=rubric
    )
    connection = api.post(
        "/api/v1/connections/",
        {
            "label": "Read-only course inbox",
            "connector": "s3",
            "config": {
                "endpoint_url": endpoint,
                "bucket": os.environ["GRADELLM_TEST_SOURCE_BUCKET"],
                "prefix": "answers/",
                "default_assignment": assignment.slug,
                "auto_evaluate": True,
            },
            "credentials": {
                "access_key_id": os.environ["GRADELLM_TEST_SOURCE_ID"],
                "secret_access_key": os.environ["GRADELLM_TEST_SOURCE_SECRET"],
            },
        },
        format="json",
    )
    assert connection.status_code == 201
    assert "credentials" not in connection.json()
    path = f"/api/v1/connections/{connection.json()['id']}/"
    probe = api.post(path + "test/", {}, format="json").json()
    assert probe["ok"] and probe["mapped"] == 1, probe.get("detail")
    assert not Submission.objects.filter(tenant=tenant).exists()
    for _ in range(2):
        assert api.post(path + "sync/", {}, format="json").status_code == 202
    submission = Submission.objects.get(tenant=tenant, assignment=assignment)
    assert submission.learner.display_name == "team-1"
    expected = {
        "report 1.md": b"Observation 17: sample A reached 42 metres in six minutes.\n",
        "data/اندازه.csv": b"metres,minutes\n42,6\n",
    }
    assert {a.path: minio(a.storage_key) for a in submission.assets.all()} == expected
    run = submission.runs.get()
    result = api.get(f"/api/v1/runs/{run.id}/").json()
    assert result["status"] in ("completed", "needs_review")
    assert result["grade"]["max_points"] == 10
    assert Evidence.objects.filter(run=run, producer="judge.panel").exists()
    response = api.post(
        "/api/v1/export-jobs/",
        {"run_ids": [str(run.id)], "formats": ["run.json"]},
        format="json",
    )
    assert response.status_code == 202
    job = ExportJob.objects.get(pk=response.json()["id"], tenant=tenant)
    assert job.status == ExportJob.Status.READY
    link = api.get(f"/api/v1/export-jobs/{job.id}/link/").json()["url"]
    download = APIClient().get(urlsplit(link).path)
    assert download.status_code == 200
    raw = b"".join(download.streaming_content)
    assert raw == minio(job.storage_key)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        report = json.loads(archive.read(manifest["entries"][0]["path"]))
        assert report["run"]["id"] == str(run.pk)
        assert report["grade"]["points"] == result["grade"]["total_points"]


def test_minio_bulk_import_preserves_utf8_and_is_read_only_on_preview(tenant, minio):
    api = _api(tenant)
    assignment = Assignment.objects.create(tenant=tenant, slug="notes", title="Notes")
    learner = Learner.objects.create(
        tenant=tenant, display_name="Reader", email="reader@example.org"
    )
    base = {"assignment": assignment.slug, "learner_email": learner.email}
    data = "اولین پاسخ\n42 m\n"
    rows = [
        {**base, "external_ref": "draft", "text": data},
        {
            **base,
            "external_ref": "revision",
            "files": [{"path": "lab/answer.txt", "text": data}],
        },
    ]
    path = "/api/v1/exports/transfer/submissions/"
    body = {"format": "json", "content": json.dumps(rows)}
    preview = api.post(path, body, format="json")
    assert preview.status_code == 200 and preview.json()["valid"]
    assert not Submission.objects.filter(tenant=tenant).exists()
    key = storage_key_for(
        hash_bytes(data.encode()), tenant_slug=tenant.slug, filename="answer.txt"
    )
    assert not storages["default"].exists(key)
    applied = api.post(path, {**body, "apply": True}, format="json")
    assert applied.status_code == 200 and applied.json()["applied"] == 2
    first, second = Asset.objects.filter(tenant=tenant).order_by("path")
    assert first.storage_key.startswith(f"assets/{tenant.slug}/")
    assert first.storage_key == second.storage_key == key
    assert first.text_content == second.text_content == data
    assert minio(first.storage_key) == read_asset_bytes(second) == data.encode()


def test_minio_preview_reads_only_the_requested_prefix(tenant, minio):
    from gradellm.api.asset_preview import PREVIEW_BYTES
    from gradellm.submissions.services import IncomingFile, ingest_submission

    assignment = Assignment.objects.create(tenant=tenant, slug="measurements", title="Readings")
    content = b"value,unit\n" + b"42,m\n" * 60_000
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        files=[IncomingFile(path="observations.csv", data=content)],
    )
    asset = submission.assets.get()
    assert not asset.text_content
    received = []

    def record_response(http_response, **kwargs):
        received.append((http_response.status_code, http_response.headers["content-length"]))

    events = storages["default"].connection.meta.client.meta.events
    events.register("after-call.s3.GetObject", record_response)
    try:
        result = _api(tenant).get(
            f"/api/v1/submissions/{submission.pk}/assets/{asset.pk}/preview/"
        )
    finally:
        events.unregister("after-call.s3.GetObject", record_response)
    assert result.status_code == 200
    assert result.json() == {"text": content[:PREVIEW_BYTES].decode(), "truncated": True}
    assert received == [(206, str(PREVIEW_BYTES + 1))]


def test_minio_upload_review_and_archive(tenant, minio, reviewer):
    api = _api(tenant)
    rubric = Rubric.objects.create(
        tenant=tenant, slug="measurement", title="Measurement", total_points=10
    )
    Criterion.objects.create(
        tenant=tenant,
        rubric=rubric,
        key="units",
        title="Units",
        description="Specify the distance in metres.",
        weight=10,
        modality_weights={"judge": 1},
    )
    rubric.refresh_fingerprint()
    assignment = Assignment.objects.create(
        tenant=tenant, slug="lab", title="Field notes", default_rubric=rubric
    )
    observation = f"Observation {uuid4().hex}: 42 metres."
    data = observation.encode() + b"\n" + b"Sample\n" * (INLINE_TEXT_LIMIT // 7 + 1)
    response = api.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "learner_name": "Synthetic learner",
            "files": SimpleUploadedFile("README.md", data, content_type="text/markdown"),
            "auto_evaluate": "false",
        },
        format="multipart",
    )
    assert response.status_code == 201
    submission = response.json()["submission"]["id"]
    asset = Asset.objects.get(tenant=tenant, submission_id=submission)
    assert not asset.text_content
    assert asset.storage_key.startswith(f"assets/{tenant.slug}/")
    assert minio(asset.storage_key) == data

    response = api.post(
        "/api/v1/runs/",
        {"submission": submission, "options": {"workers": ["agent.langgraph"]}},
        format="json",
    )
    assert response.status_code == 202
    run_id = response.json()["run"]["id"]
    result = api.get(f"/api/v1/runs/{run_id}/").json()
    assert result["status"] in ("completed", "needs_review")
    assert result["grade"]["max_points"] == 10
    assert result["grade"]["total_points"] > 0
    (copy,) = reviewer
    name, mode, original, parent, private = copy
    assert (name, mode) == ("measurement-reader", "isolated")
    assert original.startswith(observation)
    assert parent.workdir != private.workdir
    assert not Path(parent.workdir).exists() and not Path(private.workdir).exists()
    evidence = Evidence.objects.filter(run_id=run_id, producer="agent.langgraph")
    calls = evidence.get(key="agent.transcript.units").artifacts["transcript"]
    assert any(
        row["ok"] and row["tool"] == "read_file" and observation in row["result"]
        for row in calls
    )
    assert evidence.get(key="judge.units").value["score"] == 10
    assert minio(asset.storage_key) == data

    export = {"run_ids": [run_id], "formats": ["run.json"]}
    response = api.post("/api/v1/export-jobs/", export, format="json")
    assert response.status_code == 202
    job = ExportJob.objects.get(tenant=tenant, pk=response.json()["id"])
    assert job.status == ExportJob.Status.READY
    assert job.storage_key.startswith(f"exports/{tenant.slug}/{job.id}/")
    archive = minio(job.storage_key)
    assert len(archive) == job.size_bytes > 0
    job_path = f"/api/v1/export-jobs/{job.id}/"
    link = api.get(f"{job_path}link/").json()["url"]
    download = APIClient().get(urlsplit(link).path)
    assert download.status_code == 200
    assert b"".join(download.streaming_content) == archive
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        assert manifest["tenant"] == tenant.slug and manifest["runs"] == [run_id]
        (entry,) = manifest["entries"]
        report = json.loads(bundle.read(entry["path"]))
        assert report["run"]["id"] == run_id
        assert report["grade"]["points"] == result["grade"]["total_points"]

    other = _api(Tenant.objects.create(slug=f"other-{uuid4().hex}", name="Other"))
    assert other.get(f"/api/v1/submissions/{submission}/").status_code == 404
    assert other.get(f"/api/v1/runs/{run_id}/").status_code == 404
    assert other.get(job_path).status_code == 404
    assert other.get(f"{job_path}link/").status_code == 404
    assert other.post("/api/v1/export-jobs/", export, format="json").status_code == 404
