from __future__ import annotations

import csv
import io
import json

import pytest
from django.db import IntegrityError, connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from pypdf import PdfReader
from rest_framework.test import APIClient

from gradellm.boards.models import Scoreboard, Visibility
from gradellm.configuration.models import AssignmentConfigOverride
from gradellm.core.enums import AssetKind, RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.exports import transfer
from gradellm.rubrics.models import Rubric
from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride
from gradellm.submissions.models import Asset, Assignment, Learner, Submission
from gradellm.submissions.storage import read_asset_bytes
from gradellm.tenancy.models import AuditLog, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db
BASE = "/api/v1/exports/transfer/"


def _client(tenant, *scopes):
    _, key = issue_api_key(tenant=tenant, name="test-transfer", scopes=list(scopes))
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION="Bearer " + key)
    return api


@pytest.fixture
def api(tenant):
    return _client(tenant, "*")


def _post(api, dataset, data, *, apply=False):
    csv_input = isinstance(data, str)
    response = api.post(
        f"{BASE}{dataset}/",
        {
            "format": "csv" if csv_input else "json",
            "content": data if csv_input else json.dumps(data),
            "apply": apply,
        },
        format="json",
    )
    assert response.status_code == 200, response.content
    return response.json()


def test_grade_import_flags_excluded_optional_criterion_before_applying(
    api, tenant, submission, rubric
):
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=RunStatus.NEEDS_REVIEW
    )
    Grade.objects.create(tenant=tenant, run=run, total_points=10, max_points=40)
    rubric.criteria.filter(key="documentation").update(is_optional=True)
    rows = []
    for key in ("correctness", "documentation"):
        CriterionScore.objects.create(
            tenant=tenant,
            run=run,
            criterion=rubric.criteria.get(key=key),
            points=0,
            max_points=20,
            breakdown={"modalities": []},
        )
        rows.append(
            {
                "run_id": str(run.pk),
                "criterion": key,
                "points": 10,
                "reason": "Manual review of extra work",
            }
        )
    for apply in (False, True):
        result = _post(api, "grades", rows, apply=apply)
        assert not result["valid"] and result["applied"] == 0
        assert len(result["errors"]) == 1
        error = result["errors"][0]
        assert (error["row"], error["field"]) == (2, "criterion")
        assert "excluded" in error["message"]
    assert not ScoreOverride.objects.exists()


def test_preview_and_atomic_import_recheck_existing_records(api, tenant):
    rows = "\ufeffdisplay_name,email\r\nAda,ada@example.org\r\nEli,eli@example.org\r\n"
    preview = _post(api, "learners", rows)
    assert preview["valid"] and preview["count"] == 2 and preview["applied"] == 0
    assert not Learner.objects.exists()
    assert not AuditLog.objects.filter(action="transfer.imported").exists()

    Learner.objects.create(tenant=tenant, display_name="Eli", email="ELI@example.org")
    rejected = _post(api, "learners", rows, apply=True)
    assert not rejected["valid"] and rejected["errors"][0]["row"] == 2
    assert rejected["errors"][0]["field"] == "email"
    assert not Learner.objects.filter(display_name="Ada").exists()
    saved = _post(
        api, "learners", [{"display_name": "Ada", "email": "ada@example.org"}], apply=True
    )
    assert saved["applied"] == 1
    assert Learner.objects.get(pk=saved["rows"][0]["id"]).tenant == tenant
    assert AuditLog.objects.filter(action="transfer.imported", tenant=tenant).count() == 1


@pytest.mark.parametrize(
    "payload",
    [
        "display_name,email,email\nAda,a@example.org,b@example.org\n",
        "display_name,email\nAda\n",
        "display_name,email\nAda,a@example.org\nAda,A@example.org",
        [{"display_name": "Eli", "email": "eli@example.org", "user": "123"}],
        [{"email": "a@example.org", "display_name": "Ada"}] * 201,
        [None],
    ],
)
def test_bad_input_returns_errors_and_no_writes(api, payload):
    result = _post(api, "learners", payload, apply=True)
    assert result["errors"] and not result["valid"] and result["applied"] == 0
    assert not Learner.objects.exists()


def test_late_database_conflict_rolls_back_all_rows(api, monkeypatch):
    original = transfer.AssignmentRow.create

    def fail_second(row, validated_data):
        if validated_data["slug"] == "b":
            raise IntegrityError("simulated conflict")
        return original(row, validated_data)

    monkeypatch.setattr(transfer.AssignmentRow, "create", fail_second)
    result = _post(api, "assignments", "slug,title\na,First\nb,Second", apply=True)
    assert result["applied"] == 0 and result["errors"][0]["row"] == 2
    assert not Assignment.objects.exists()


def test_tenant_relations_and_scoreboard_privacy(api, tenant, rubric):
    foreign = Tenant.objects.create(slug="foreign", name="Foreign")
    foreign_rubric = Rubric.objects.create(tenant=foreign, slug="x", title="Other")
    assignment = {
        "slug": "capstone",
        "title": "Final project",
        "default_rubric": str(foreign_rubric.id),
    }
    result = _post(api, "assignments", [assignment], apply=True)
    assert result["errors"][0]["field"] == "default_rubric"
    assignment["default_rubric"] = str(rubric.pk)
    saved = _post(api, "assignments", [assignment], apply=True)
    assert saved["applied"] == 1
    board = {"slug": "class", "title": "Class", "assignments": ["capstone"]}
    assert not _post(api, "scoreboards", [{**board, "visibility": "link"}], apply=True)["valid"]
    assert _post(api, "scoreboards", [board], apply=True)["applied"] == 1
    record = Scoreboard.objects.get(tenant=tenant)
    assert record.visibility == Visibility.PRIVATE
    assert record.released_only and not record.include_held
    assert record.assignments.get().default_rubric == rubric
    response = api.get(BASE + "scoreboards/json/")
    assert response.json()[0]["assignments"] == ["capstone"]
    assert record.share_token not in response.content.decode()
    assert not _post(_client(foreign, "*"), "scoreboards", [board])["valid"]


def test_staff_can_import_inline_text_without_dispatch_or_external_storage(
    api, assignment, learner, django_capture_on_commit_callbacks
):
    base = {"assignment": assignment.slug, "learner_email": learner.email}
    rows = [
        {**base, "external_ref": "first", "text": "  a short essay\n"},
        {
            **base,
            "external_ref": "second",
            "files": [{"path": "src/main.py", "text": "print(123)\n"}],
        },
    ]
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        saved = _post(api, "submissions", rows, apply=True)
    assert saved["applied"] == 2, saved
    assert not callbacks
    assert not EvaluationRun.objects.exists()
    essay, program = Submission.objects.order_by("attempt")
    assert essay.learner == learner and essay.assignment == assignment
    assert read_asset_bytes(essay.assets.get()) == b"  a short essay\n"
    code = program.assets.get()
    assert code.path == "src/main.py" and code.language == "python"
    assert code.storage_key == "" and code.content_hash
    assert not _post(api, "submissions", rows, apply=True)["valid"]
    exported = api.get(BASE + "submissions/json/?assignment=" + assignment.slug)
    assert exported.json()[0]["files"] == rows[1]["files"]
    assert "metadata" not in exported.json()[0]


def _submission_rows(client, fmt):
    response = client.get(f"{BASE}submissions/{fmt}/")
    assert response.status_code == 200, response.content
    if fmt == "json":
        return response.json()
    rows = list(csv.DictReader(io.StringIO(response.content.decode())))
    for row in rows:
        row["files"] = json.loads(row["files"])
    return rows


@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_submission_downloads_require_both_scopes_for_file_text(tenant, submission, fmt):
    grader_only = _client(tenant, "run.override")
    assert grader_only.get(f"{BASE}submissions/{fmt}/").status_code == 403
    reader = _client(tenant, "submission.read")
    with CaptureQueriesContext(connection) as queries:
        row = _submission_rows(reader, fmt)[0]
    assert all("text_content" not in query["sql"] for query in queries)
    assert row["learner_email"] == submission.learner.email
    assert row["files"] == [{"path": a.path, "text": None} for a in submission.assets.all()]
    grader = _client(tenant, "submission.read", "run.override")
    row = _submission_rows(grader, fmt)[0]
    assert row["files"] == [
        {"path": a.path, "text": a.text_content} for a in submission.assets.all()
    ]


@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_anonymous_downloads_hide_source_and_identifiers_per_assignment(
    api, tenant, submission, fmt
):
    assignment = Assignment.objects.create(tenant=tenant, slug="blind", title="Blind grading")
    AssignmentConfigOverride.objects.create(
        tenant=tenant,
        assignment=assignment,
        payload={"privacy": {"anonymise_learner_names": True}},
    )
    anonymous = Submission.objects.create(
        tenant=tenant,
        assignment=assignment,
        learner=submission.learner,
        external_ref="Ada-Lovelace-1",
    )
    Asset.objects.create(
        tenant=tenant,
        submission=anonymous,
        kind=AssetKind.MARKDOWN,
        path="Ada-Lovelace.md",
        text_content="Author: Ada Lovelace",
    )
    rows = {row["assignment"]: row for row in _submission_rows(api, fmt)}
    assert rows["blind"]["learner_email"] == rows["blind"]["external_ref"] == ""
    assert rows["blind"]["files"] == []
    assert int(rows["blind"]["file_count"]) == 1
    assert rows[submission.assignment.slug]["files"][0]["text"]


@pytest.mark.parametrize("dataset", ["grades", "reports"])
@pytest.mark.parametrize("fmt", ["json", "csv", "pdf"])
def test_grade_downloads_respect_anonymity_per_assignment(
    api, tenant, submission, rubric, dataset, fmt
):
    blind = Assignment.objects.create(tenant=tenant, slug="blind", title="Blind grading")
    AssignmentConfigOverride.objects.create(
        tenant=tenant,
        assignment=blind,
        payload={"privacy": {"anonymise_learner_names": True}},
    )
    learner = Learner.objects.create(tenant=tenant, display_name="Lee", email="lee@example.org")
    anonymous = Submission.objects.create(tenant=tenant, assignment=blind, learner=learner)
    for work in (submission, anonymous):
        run = EvaluationRun.objects.create(
            tenant=tenant, submission=work, rubric=rubric, status=RunStatus.COMPLETED
        )
        Grade.objects.create(tenant=tenant, run=run, total_points=10, max_points=40)
        CriterionScore.objects.create(
            tenant=tenant,
            run=run,
            criterion=rubric.criteria.get(key="correctness"),
            points=10,
            max_points=40,
        )
    response = api.get(f"{BASE}{dataset}/{fmt}/")
    assert response.status_code == 200
    if fmt == "pdf":
        text = PdfReader(io.BytesIO(response.content)).pages[0].extract_text()
        assert blind.slug in text and submission.learner.email in text
        assert learner.email not in text
    else:
        rows = (
            response.json()
            if fmt == "json"
            else csv.DictReader(io.StringIO(response.content.decode()))
        )
        emails = {row["assignment"]: row["learner_email"] for row in rows}
        assert emails == {blind.slug: "", submission.assignment.slug: submission.learner.email}


@pytest.mark.parametrize("fmt", ["json", "csv"])
def test_grader_downloads_omit_credential_and_unsupported_text(api, tenant, submission, fmt):
    blocked = {
        "nested/.ENV.local": AssetKind.CONFIG,
        "nested/private.PEM": AssetKind.CONFIG,
        "nested/id_ed25519": AssetKind.SOURCE_CODE,
        "nested/.npmrc": AssetKind.CONFIG,
        "image.png": AssetKind.IMAGE,
    }
    for path, kind in blocked.items():
        Asset.objects.create(
            tenant=tenant,
            submission=submission,
            path=path,
            kind=kind,
            text_content="restricted",
        )
    row = _submission_rows(api, fmt)[0]
    files = {entry["path"]: entry["text"] for entry in row["files"]}
    assert all(files[path] is None for path in blocked)
    assert files["src/inventory.py"]


@pytest.mark.parametrize(
    "files",
    [
        [{"path": "../secret", "text": "data"}],
        [{"path": "/absolute", "text": "data"}],
        [{"path": "archive.zip", "text": "zip"}],
        [{"path": "a", "text": "data"}, {"path": "a/b", "text": "nested"}],
        [{"path": "a", "url": "https://example.invalid"}],
        [{"path": "a", "text": "a" * (transfer.MAX_TEXT + 1)}],
    ],
)
def test_files_are_inline_only(api, assignment, learner, files):
    payload = {
        "assignment": assignment.slug,
        "learner_email": learner.email,
        "external_ref": "invalid",
        "files": files,
    }
    rejected = _post(api, "submissions", [payload], apply=True)
    assert not rejected["valid"] and rejected["errors"][0]["field"] == "files"
    assert not Submission.objects.exists()


def test_grade_import_locks_grade_before_score(api, tenant, submission, rubric):
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=RunStatus.COMPLETED
    )
    Grade.objects.create(tenant=tenant, run=run, total_points=10, max_points=40)
    CriterionScore.objects.create(
        tenant=tenant,
        run=run,
        criterion=rubric.criteria.get(key="correctness"),
        points=10,
        max_points=40,
    )
    row = {
        "run_id": str(run.pk),
        "criterion": "correctness",
        "points": 18,
        "reason": "Reviewed manually",
    }
    with CaptureQueriesContext(connection) as queries:
        assert _post(api, "grades", [row], apply=True)["applied"] == 1
    tables = [Grade._meta.db_table, CriterionScore._meta.db_table]
    reads = [
        (table, query["sql"])
        for query in queries
        for table in tables
        if f'FROM "{table}"' in query["sql"]
    ]
    assert [table for table, _ in reads[:2]] == tables
    if connection.features.has_select_for_update:
        assert all("FOR UPDATE" in sql for _, sql in reads[:2])
    if connection.vendor == "postgresql":
        assert any(
            "FOR NO KEY UPDATE" in query["sql"]
            for query in queries
            if f'FROM "{Tenant._meta.db_table}"' in query["sql"]
        )
        assert "FOR UPDATE OF" in reads[1][1]


def test_corrections_require_existing_unreleased_scores_and_never_publish(
    api, tenant, submission, rubric
):
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=RunStatus.NEEDS_REVIEW
    )
    grade = Grade.objects.create(tenant=tenant, run=run, total_points=10, max_points=40)
    score = CriterionScore.objects.create(
        tenant=tenant,
        run=run,
        criterion=rubric.criteria.get(key="correctness"),
        points=10,
        max_points=40,
    )
    row = api.get(BASE + "grades/json/").json()[0]
    assert row["original_points"] == 10 and row["run_id"] == str(run.pk)
    row["points"] = 18
    assert not _post(api, "grades", [row], apply=True)["valid"]
    row["reason"] = "Manual verification of the test case."
    for changes in (
        {"points": 41},
        {"points": "NaN"},
        {"original_points": 5},
        {"criterion": "other"},
    ):
        assert not _post(api, "grades", [{**row, **changes}], apply=True)["valid"]
    assert _post(api, "grades", [row])["valid"]
    assert not ScoreOverride.objects.exists()
    applied = _post(api, "grades", [row], apply=True)
    assert applied["applied"] == 1, applied
    grade.refresh_from_db()
    score.refresh_from_db()
    assert grade.total_points == score.points == 18
    assert grade.released_at is None
    assert not ScoreOverride.objects.get().use_for_calibration
    assert not _post(api, "grades", [row], apply=True)["valid"]
    grade.released_at = timezone.now()
    grade.save()
    assert not _post(api, "grades", [{**row, "points": 12, "original_points": 18}], apply=True)[
        "valid"
    ]
    assert ScoreOverride.objects.count() == 1
    report = api.get(BASE + "reports/json/").json()[0]
    assert report["total_points"] == 18 and report["released_at"]


def test_permissions_and_foreign_data_are_isolated(api, tenant, learner):
    owner = _client(Tenant.objects.create(slug="second", name="Second"), "*")
    assert owner.get(BASE + "learners/json/").json() == []
    own = _client(tenant, "submission.read_own", "submission.write", "run.read_own")
    assert own.get(BASE + "learners/csv/").status_code == 403
    assert own.post(BASE + "submissions/", {}, format="json").status_code == 403
    reader = _client(tenant, "run.read", "submission.read")
    assert reader.post(BASE + "grades/", {}, format="json").status_code == 403
    assert reader.post(BASE + "learners/", {}, format="json").status_code == 403
    assert api.post(BASE + "reports/", {}, format="json").status_code == 404


def test_downloads_escape_spreadsheet_cells_and_use_real_pdf(api, tenant):
    value = "  =SUM(2,3)"
    Learner.objects.create(tenant=tenant, display_name=value, email="x@example.org")
    response = api.get(BASE + "learners/csv/")
    assert "attachment" in response["Content-Disposition"]
    assert "no-store" in response["Cache-Control"]
    table = list(csv.reader(io.StringIO(response.content.decode())))
    assert table[1][0] == "'" + value
    assert api.get(BASE + "learners/json/").json()[0]["display_name"] == value
    pdf = api.get(BASE + "learners/pdf/")
    assert pdf["Content-Type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")
