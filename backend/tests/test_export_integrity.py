from __future__ import annotations

import json
import zipfile
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from gradellm.configuration.policy import release_payload
from gradellm.core.enums import EvidenceKind, Modality
from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.exports import services
from gradellm.exports.models import ExportJob
from gradellm.exports.redaction import RedactionPolicy
from gradellm.exports.snapshot import evidence_snapshot
from gradellm.feedback.generator import generate_feedback
from gradellm.scoring.aggregator import aggregate_run
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


@pytest.fixture
def run(tenant, submission, rubric):
    return EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)


def test_anonymous_evidence_scrubs_filenames_used_as_keys(tenant, run):
    asset = run.submission.assets.first()
    asset.path = "private-owner.py"
    asset.save(update_fields=["path"])
    Evidence.objects.create(
        tenant=tenant,
        run=run,
        asset=asset,
        kind=EvidenceKind.ANNOTATION,
        modality=Modality.HUMAN,
        key="notes",
        producer="fixture",
        value={asset.path: "line 1"},
    )
    row = evidence_snapshot(run, policy=RedactionPolicy.anonymous(tenant))["rows"][0]
    assert asset.path not in json.dumps(row)
    assert row["value_json"] == {row["asset_path"]: "line 1"}
    assert evidence_snapshot(run)["rows"][0]["value_json"] == {asset.path: "line 1"}


@pytest.mark.parametrize(
    "value",
    [
        {"passed": False},
        {"hidden": True, "passed": False, "stdout": "private", "stderr": "private"},
    ],
)
def test_evidence_exports_hide_legacy_test_output(tenant, run, value):
    Evidence.objects.create(
        tenant=tenant,
        run=run,
        kind=EvidenceKind.VIOLATION,
        modality=Modality.EXECUTION,
        key="tests.defined.case.suite.example",
        producer="fixture",
        summary="private expected value",
        value=value,
    )
    row = evidence_snapshot(run)["rows"][0]
    assert row["summary"] == "Hidden test failed."
    assert row["value_json"] == {"hidden": True, "passed": False}


@pytest.fixture
def legacy_hidden_case(run):
    return run.evidence.create(
        tenant=run.tenant,
        criterion=run.rubric.criteria.get(key="correctness"),
        kind=EvidenceKind.VIOLATION,
        modality=Modality.EXECUTION,
        key="tests.defined.case.suite.hidden",
        producer="tests.defined",
        summary="Expected the private answer 12345",
        value={"passed": False},
    )


@pytest.mark.parametrize(
    ("kind", "value", "expected"),
    [
        (EvidenceKind.VIOLATION, {"passed": False}, "Hidden test failed."),
        (EvidenceKind.SATISFACTION, {"hidden": True, "passed": True}, "Hidden test passed."),
    ],
)
def test_regenerated_feedback_hides_legacy_test_output(
    run, legacy_hidden_case, kind, value, expected
):
    hidden = legacy_hidden_case
    hidden.kind = kind
    hidden.value = value
    hidden.save()
    public = run.evidence.create(
        tenant=run.tenant,
        criterion=hidden.criterion,
        kind=EvidenceKind.SATISFACTION,
        modality=Modality.EXECUTION,
        key="tests.defined.case.suite.visible",
        producer="tests.defined",
        summary="Public example passed",
        value={"passed": True, "stdout": "ok", "stderr": ""},
    )
    report = generate_feedback(run, aggregate_run(run))
    assert expected in report.summary and public.summary in report.summary
    assert hidden.summary not in str(report.body)
    assert run.feedback.get(body=expected).citations[0]["summary"] == expected
    assert run.feedback.get(body=public.summary).citations[0]["summary"] == public.summary
    hidden.refresh_from_db()
    assert hidden.summary == "Expected the private answer 12345"


def test_release_payload_hides_legacy_test_output(run, legacy_hidden_case):
    aggregate_run(run)
    assert release_payload(run)["evidence"] == [
        {"key": legacy_hidden_case.key, "summary": "Hidden test failed."}
    ]


def test_criterion_breakdown_hides_legacy_test_output(run, legacy_hidden_case):
    hidden = legacy_hidden_case
    hidden.kind = EvidenceKind.ERROR
    hidden.value = {"hidden": True, "skipped": True}
    hidden.save()
    aggregate_run(run)
    score = run.criterion_scores.get(criterion=hidden.criterion)
    assert score.breakdown["errors"] == ["Hidden test skipped."]


@pytest.mark.django_db(transaction=True)
def test_migration_sanitizes_stored_hidden_feedback_only(run, legacy_hidden_case):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from django.utils import timezone

    from gradellm.feedback.models import FeedbackReport
    from gradellm.scoring.models import CriterionScore

    hidden = legacy_hidden_case
    private = hidden.summary
    citation = {**hidden.as_citation(), "summary": private}
    public = {"key": "syntax.valid", "summary": "Code parses"}
    item = {"body": private, "citations": [citation, public]}
    stored = run.feedback.create(tenant=run.tenant, sentiment="weakness", **item)
    breakdown = {"errors": [private, "Other diagnostic"]}
    score = CriterionScore.objects.create(
        tenant=run.tenant, run=run, criterion=hidden.criterion, breakdown=breakdown
    )
    released = timezone.now()
    report = FeedbackReport.objects.create(
        tenant=run.tenant,
        run=run,
        summary=f"Score unchanged.\n\nMost costly issues: {private}; Other issue.",
        body={"weaknesses": [item], "criteria": [{"breakdown": breakdown}]},
        released_at=released,
    )
    latest = MigrationExecutor(connection).loader.graph.leaf_nodes("feedback")
    for _ in range(2):
        MigrationExecutor(connection).migrate([("feedback", "0002_private_adjustments")])
        MigrationExecutor(connection).migrate(latest)
    for record in (report, stored, score, hidden):
        record.refresh_from_db()
    assert report.released_at == released
    assert report.summary == (
        "Score unchanged.\n\nMost costly issues: Hidden test failed.; Other issue."
    )
    assert stored.body == stored.citations[0]["summary"] == "Hidden test failed."
    assert stored.citations[1] == public
    assert report.body["weaknesses"] == [{"body": stored.body, "citations": stored.citations}]
    assert score.breakdown["errors"] == ["Hidden test failed.", "Other diagnostic"]
    assert report.body["criteria"][0]["breakdown"] == score.breakdown
    assert hidden.summary == private


def test_missing_or_ambiguous_run_selection_cannot_queue_partial_archives(
    tenant, assignment, run
):
    _, key = issue_api_key(tenant=tenant, name="fixture", scopes=["*"])
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION="Bearer " + key)
    path = "/api/v1/export-jobs/"
    partial = api.post(path, {"run_ids": [str(run.id), str(uuid4())]}, format="json")
    assert partial.status_code == 404
    ambiguous = api.post(
        path, {"assignment": str(assignment.id), "run_ids": [str(run.id)]}, format="json"
    )
    assert ambiguous.status_code == 400
    assert not ExportJob.objects.exists()


def test_run_disappearing_after_queueing_fails_the_job(tenant, run):
    job = services.create_export_job(tenant=tenant, run_ids=[str(run.pk)], formats=["run.json"])
    run.delete()
    services.run_export_job(job)
    job.refresh_from_db()
    assert job.status == ExportJob.Status.FAILED
    assert job.finished_at and not job.storage_key


def test_redelivery_recovers_a_claim_abandoned_during_build(tenant, run):
    from django.utils import timezone

    from gradellm.exports.tasks import build_export_archive

    job = services.create_export_job(tenant=tenant, run_ids=[str(run.pk)], formats=["run.json"])
    ExportJob.objects.filter(pk=job.pk).update(
        status=ExportJob.Status.RUNNING, started_at=timezone.now()
    )
    result = build_export_archive.run(str(job.pk))
    assert result["status"] == ExportJob.Status.READY
    job.refresh_from_db()
    with job.open_archive() as source, zipfile.ZipFile(source) as archive:
        assert json.loads(archive.read("manifest.json"))["runs"] == [str(run.pk)]
    assert build_export_archive.run(str(job.pk))["skipped"]


@pytest.mark.django_db(transaction=True)
def test_concurrent_redeliveries_only_build_one_archive(tenant, run, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connection, connections
    from django.utils import timezone

    if connection.vendor != "postgresql":
        pytest.skip("Uses separate PostgreSQL sessions")
    job = services.create_export_job(tenant=tenant, run_ids=[str(run.pk)], formats=["run.json"])
    ExportJob.objects.filter(pk=job.pk).update(
        status=ExportJob.Status.RUNNING, started_at=timezone.now()
    )
    builds = []
    build = services._build_archive
    ready = Barrier(2, timeout=10)

    def counted(claimed, runs):
        builds.append(claimed.pk)
        return build(claimed, runs)

    def deliver():
        try:
            stale = ExportJob.objects.get(pk=job.pk)
            ready.wait()
            return services.run_export_job(stale).status
        finally:
            connections.close_all()

    monkeypatch.setattr(services, "_build_archive", counted)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(deliver) for _ in range(2)]
        assert [f.result(timeout=20) for f in futures] == [ExportJob.Status.READY] * 2
    assert builds == [job.pk]


def test_storage_failure_is_terminal_and_private(tenant, run, monkeypatch):
    job = services.create_export_job(tenant=tenant, run_ids=[str(run.pk)], formats=["run.json"])

    def unavailable(self, data, *, ttl_hours):
        raise OSError("private backend details")

    monkeypatch.setattr(ExportJob, "store_archive", unavailable)
    services.run_export_job(job)
    job.refresh_from_db()
    assert job.status == ExportJob.Status.FAILED and job.finished_at
    assert "store" in job.error and "private backend details" not in job.error
    assert not job.is_downloadable
    assert not job.contents and job.item_count == 0


def test_job_counts_the_runs_in_the_manifest_once(tenant, run, monkeypatch):
    job = services.create_export_job(
        tenant=tenant, run_ids=[str(run.pk)], formats=["run.json", "run.json"]
    )
    calls = []
    original = services.runs_for_job

    def selected(request):
        calls.append(request.pk)
        return original(request)

    monkeypatch.setattr(services, "runs_for_job", selected)
    services.run_export_job(job)
    services.run_export_job(job)
    job.refresh_from_db()
    assert job.is_downloadable, job.error
    with job.open_archive() as source, zipfile.ZipFile(source) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert len(archive.namelist()) == 2
    assert manifest["runs"] == [str(run.pk)]
    assert manifest["entries"] == job.contents and len(job.contents) == 1
    assert job.item_count == 1
    assert calls == [job.pk]
