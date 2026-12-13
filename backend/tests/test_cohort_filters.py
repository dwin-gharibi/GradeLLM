from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.evaluation.models import EvaluationRun
from gradellm.submissions.models import Assignment, Submission
from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant, settings):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    user = get_user_model().objects.create_user(username="lecturer")
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.mark.parametrize("change", ["instructions", "rubric"])
def test_guided_admission_requires_the_reviewed_brief(api, submission, rubric, change):
    from uuid import uuid4

    assignment = submission.assignment
    options = f"/api/v1/assignments/{assignment.pk}/grading-options/"

    def revision():
        return api.get(options, {"rubric": rubric.pk}).json()["brief_revision"]

    body = {
        "submission": str(submission.pk),
        "rubric": str(rubric.pk),
        "grading_request_id": uuid4().hex,
        "reviewed_brief": revision(),
    }
    if change == "instructions":
        Assignment.objects.filter(pk=assignment.pk).update(instructions="Different question")
    else:
        rubric.pass_threshold = 0.97
        rubric.save()
        rubric.refresh_fingerprint()
    rejected = api.post("/api/v1/runs/", body, format="json")
    assert rejected.status_code == 400 and "changed" in rejected.json()["detail"]
    assert not submission.runs.exists()
    body["reviewed_brief"] = revision()
    accepted = api.post("/api/v1/runs/", body, format="json")
    assert accepted.status_code == 202, accepted.content
    Assignment.objects.filter(pk=assignment.pk).update(instructions="Another edit")
    retry = api.post("/api/v1/runs/", body, format="json")
    assert (
        retry.status_code == 202 and retry.json()["run"]["id"] == accepted.json()["run"]["id"]
    )
    assert submission.runs.count() == 1


def test_guided_admission_handles_an_assignment_removed_after_lookup(submission, rubric):
    from gradellm.core.exceptions import ConfigurationError
    from gradellm.evaluation.services import brief_revision, create_run

    revision = brief_revision(submission.assignment, rubric)
    Assignment.objects.filter(pk=submission.assignment_id).delete()
    with pytest.raises(ConfigurationError, match="assignment is no longer available"):
        create_run(submission=submission, rubric=rubric, reviewed_brief=revision)
    assert not EvaluationRun.objects.filter(submission_id=submission.pk).exists()


@pytest.mark.parametrize("guided", [True, False])
def test_replacement_work_must_be_reviewed_before_admission(
    api, tenant, assignment, learner, rubric, guided
):
    from uuid import uuid4

    from gradellm.evaluation.services import brief_revision
    from gradellm.submissions.services import IncomingFile, ingest_submission

    def submit(data):
        return ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            source="canvas",
            external_ref="stable-reference",
            files=[IncomingFile(path="answer.txt", data=data)],
        )

    reviewed = submit(b"first answer")
    body = {
        "submission": str(reviewed.pk),
        "rubric": str(rubric.pk),
        "reviewed_attempt": reviewed.attempt,
    }
    if guided:
        body.update(
            grading_request_id=uuid4().hex,
            reviewed_brief=brief_revision(assignment, rubric),
        )
    replacement = submit(b"replacement answer")
    assert replacement.pk == reviewed.pk and replacement.attempt == reviewed.attempt + 1
    rejected = api.post("/api/v1/runs/", body, format="json")
    assert rejected.status_code == 400 and "attempt" in rejected.json()["detail"]
    assert not reviewed.runs.exists()

    body["reviewed_attempt"] = replacement.attempt
    accepted = api.post("/api/v1/runs/", body, format="json")
    assert accepted.status_code == 202, accepted.content
    assert reviewed.runs.get().options["reviewed_attempt"] == replacement.attempt
    assert submit(b"third answer").pk != reviewed.pk
    assert reviewed.assets.get().text_content == "replacement answer"


def test_guided_admission_locks_assignment_before_submission(api, submission, rubric):
    from uuid import uuid4

    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from gradellm.evaluation.services import brief_revision

    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row locks")
    body = {
        "submission": str(submission.pk),
        "grading_request_id": uuid4().hex,
        "reviewed_brief": brief_revision(submission.assignment, rubric),
        "reviewed_attempt": submission.attempt,
    }
    with CaptureQueriesContext(connection) as queries:
        response = api.post("/api/v1/runs/", body, format="json")
    assert response.status_code == 202, response.content
    locked = [
        model
        for query in queries
        if "FOR UPDATE" in query["sql"] or "FOR NO KEY UPDATE" in query["sql"]
        for model in (Assignment, Submission)
        if f'FROM "{model._meta.db_table}"' in query["sql"]
    ]
    assert locked[:2] == [Assignment, Submission]


def test_ordinary_admission_locks_submission_before_tenant(api, submission):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from gradellm.tenancy.models import Tenant

    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row locks")
    with CaptureQueriesContext(connection) as queries:
        response = api.post("/api/v1/runs/", {"submission": str(submission.pk)}, format="json")
    assert response.status_code == 202, response.content
    locked = [
        model
        for query in queries
        if "FOR UPDATE" in query["sql"] or "FOR NO KEY UPDATE" in query["sql"]
        for model in (Submission, Tenant)
        if f'FROM "{model._meta.db_table}"' in query["sql"]
    ]
    assert locked[:2] == [Submission, Tenant]


@pytest.mark.parametrize("action", ["replay", "requeue", "rejudge"])
def test_bulk_action_rechecks_even_if_the_brief_was_preloaded(
    assignment, submission, rubric, action
):
    from gradellm import actions
    from gradellm.actions.base import ActionRefused
    from gradellm.core.enums import RunStatus
    from gradellm.core.exceptions import ConfigurationError
    from gradellm.evaluation.services import brief_revision, create_run, replay_run

    run = create_run(submission=submission, reviewed_brief=brief_revision(assignment, rubric))
    EvaluationRun.objects.filter(pk=run.pk).update(status=RunStatus.COMPLETED)
    run = EvaluationRun.objects.select_related("submission__assignment", "rubric").get(
        pk=run.pk
    )
    Assignment.objects.filter(pk=assignment.pk).update(instructions="Task edited during batch")
    with pytest.raises((ConfigurationError, ActionRefused), match="changed"):
        if action == "replay":
            replay_run(run)
        elif action == "requeue":
            actions.requeue(run=run, actor=None)
        else:
            actions.rejudge(run=run, actor=None, judges=["unconfigured"])
    assert not run.replays.exists()


@pytest.mark.parametrize("change", ["instructions", "deadline", "rate", "unchanged"])
def test_worker_revalidates_the_admitted_brief(assignment, submission, rubric, change):
    from gradellm.core.enums import RunStatus
    from gradellm.evaluation.services import brief_revision, create_run
    from gradellm.evaluation.tasks import execute_run

    revision = brief_revision(assignment, rubric)
    run = create_run(
        submission=submission,
        rubric=rubric,
        reviewed_brief=revision,
        options={"workers": ["structure.inspect"]},
    )
    edits = {
        "instructions": {"instructions": "Grade a different task"},
        "deadline": {"due_at": submission.submitted_at - timedelta(days=2)},
        "rate": {"late_penalty_per_day": 0.35},
    }
    if change in edits:
        Assignment.objects.filter(pk=assignment.pk).update(**edits[change])
    execute_run.run(str(run.pk))
    run.refresh_from_db()
    if change == "unchanged":
        assert run.status in {RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW}
        assert run.steps.exists()
    else:
        assert run.status == RunStatus.FAILED and "changed" in run.error
        assert not run.steps.exists() and not hasattr(run, "grade")
        assert run.pending_followup is None
    assert run.options["reviewed_brief"] == revision


@pytest.mark.parametrize("action", ["rejudge", "requeue", "replay"])
def test_run_actions_refuse_a_changed_brief_before_dispatch(
    api, assignment, submission, rubric, action
):
    from gradellm.core.enums import RunStatus
    from gradellm.evaluation.services import brief_revision, create_run

    run = create_run(submission=submission, reviewed_brief=brief_revision(assignment, rubric))
    EvaluationRun.objects.filter(pk=run.pk).update(status=RunStatus.COMPLETED)
    Assignment.objects.filter(pk=assignment.pk).update(instructions="New task")
    body = {"judges": ["unconfigured"]} if action == "rejudge" else {}
    response = api.post(f"/api/v1/runs/{run.pk}/{action}/", body, format="json")
    assert response.status_code in (400, 409)
    assert "changed" in response.json()["detail"]
    assert not run.steps.exists() and not run.replays.exists()


@pytest.mark.parametrize("action", ["requeue", "replay"])
def test_repeating_a_run_cannot_silently_accept_edited_tests(
    api, tenant, assignment, submission, action
):
    from gradellm.core.enums import RunStatus
    from gradellm.evaluation.services import create_run
    from gradellm.testing.models import TestCase, TestSuite

    suite = TestSuite.objects.create(
        tenant=tenant, assignment=assignment, slug="sum", title="Sum"
    )
    case = TestCase.objects.create(tenant=tenant, suite=suite, key="sum", command="check sum")
    run = create_run(submission=submission, options={"test_suite_ids": [str(suite.pk)]})
    EvaluationRun.objects.filter(pk=run.pk).update(status=RunStatus.COMPLETED)
    TestCase.objects.filter(pk=case.pk).update(command="check product")
    url = f"/api/v1/runs/{run.pk}/{action}/"
    rejected = api.post(url, {}, format="json")
    assert rejected.status_code in (400, 409)
    assert "test" in rejected.json()["detail"].lower()
    assert not run.replays.exists()

    TestCase.objects.filter(pk=case.pk).update(command=case.command)
    accepted = api.post(url, {}, format="json")
    assert accepted.status_code == 202, accepted.content
    assert (
        run.replays.get().options["test_suite_fingerprints"]
        == run.options["test_suite_fingerprints"]
    )


def test_latest_status_and_file_search_work_together(api, tenant, submission, rubric):
    other = Submission.objects.create(tenant=tenant, assignment=submission.assignment)
    for status in ("failed", "completed"):
        EvaluationRun.objects.create(
            tenant=tenant, submission=submission, rubric=rubric, status=status
        )
    url = "/api/v1/submissions/"
    rows = api.get(url, {"search": "Ada inventory.py", "latest_status": "completed"}).json()
    assert rows["count"] == 1
    assert rows["results"][0]["latest_status"] == "completed"
    assert api.get(url, {"latest_status": "failed"}).json()["count"] == 0
    assert api.get(url, {"latest_status": "ungraded"}).json()["results"][0]["id"] == str(
        other.id
    )
    assert api.get(url, {"latest_status": "unknown"}).status_code == 400


def test_status_of_an_unreleased_run_is_private(tenant, submission, rubric, learner):
    user = get_user_model().objects.create_user(username="student")
    Membership.objects.create(tenant=tenant, user=user, role=Role.STUDENT)
    learner.user = user
    learner.save(update_fields=["user"])
    EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    client = APIClient()
    client.force_authenticate(user=user)
    for status in ("failed", "pending"):
        rows = client.get("/api/v1/submissions/", {"latest_status": status}).json()
        assert rows["count"] == 1
        assert "latest_status" not in rows["results"][0]


def test_runs_searchable_by_learner_assignment_and_id(api, tenant, submission, rubric):
    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    url = "/api/v1/runs/"
    for term in ("Lovelace", "inventory", str(run.id)[:8]):
        rows = api.get(url, {"search": term}).json()
        assert rows["count"] == 1
        assert rows["results"][0]["learner_name"] == "Ada Lovelace"
        assert rows["results"][0]["assignment_title"] == "Inventory tracker"
    assert api.get(url, {"search": "Turing"}).json()["count"] == 0
    assert api.get(f"{url}{run.id}/").json()["learner_name"] == "Ada Lovelace"


def test_assignment_filter_before_pagination(api, tenant, assignment):
    due = Assignment.objects.create(
        tenant=tenant, title="Essay", slug="essay", due_at=timezone.now() + timedelta(days=1)
    )
    for schedule, expected in [
        ("upcoming", due),
        ("unassigned", due),
        ("undated", assignment),
    ]:
        params = {"schedule": schedule, "page_size": 1}
        rows = api.get("/api/v1/assignments/", params).json()
        assert rows["count"] == 1
        assert rows["results"][0]["id"] == str(expected.id)


def test_integrity_window_is_scoped_to_the_assignment(api, tenant, submission, rubric):
    from gradellm.evidence.models import Evidence

    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    Evidence.objects.create(
        tenant=tenant, run=run, kind="violation", key="integrity.exact_duplicate"
    )
    other = Assignment.objects.create(tenant=tenant, title="Other", slug="other")
    url = "/api/v1/runs/integrity-findings/"
    rows = api.get(url, {"assignment": submission.assignment_id}).json()
    assert rows["read"] == 1
    assert rows["findings"][0]["learner"] == "Ada Lovelace"
    assert rows["findings"][0]["submissionId"] == str(submission.id)
    assert api.get(url, {"assignment": other.id}).json() == {"read": 0, "findings": []}
    assert api.get(url).status_code == 400


def test_grading_options_and_worker_respect_selected_suites(
    api, tenant, assignment, rubric, submission
):
    from types import SimpleNamespace

    from gradellm.core.exceptions import ConfigurationError
    from gradellm.evaluation.services import create_run
    from gradellm.testing.models import TestCase, TestSuite
    from gradellm.testing.worker import DefinedTestWorker

    first = TestSuite.objects.create(
        tenant=tenant, assignment=assignment, slug="first", title="First"
    )
    TestCase.objects.create(tenant=tenant, suite=first, key="first", command="true")
    second = TestSuite.objects.create(
        tenant=tenant, rubric=rubric, slug="second", title="Second"
    )
    third = TestSuite.objects.create(
        tenant=tenant, rubric=rubric, slug="third", title="Paused", is_active=False
    )
    url = f"/api/v1/assignments/{assignment.id}/grading-options/"
    rows = api.get(url, {"rubric": rubric.id}).json()
    assert rows["max_panel_size"] >= 1
    assert {row["id"] for row in rows["suites"]} == {str(first.id), str(second.id)}
    assert sum(row["active_cases"] for row in rows["suites"]) == 1

    def selected(options):
        run = create_run(submission=submission, rubric=rubric, options=options)
        return DefinedTestWorker()._suites(SimpleNamespace(run_id=run.id))

    assert selected({}) == [first, second]
    assert selected({"test_suite_ids": []}) == []
    assert selected({"test_suite_ids": [str(first.id)]}) == [first]
    with pytest.raises(ConfigurationError):
        selected({"test_suite_ids": [str(third.id)]})
    with pytest.raises(ConfigurationError):
        selected({"test_suite_ids": ["not-a-uuid"]})


def test_search_evidence_keys_uses_latest_run_and_hides_unreleased_data(
    api, tenant, submission, rubric
):
    from gradellm.evidence.models import Evidence

    for _ in range(2):
        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        Evidence.objects.create(
            tenant=tenant,
            run=run,
            key="tests.add",
            kind="metric",
            modality="execution",
            summary="internal details",
        )
    url = "/api/v1/runs/evidence-keys/"
    assert api.get(url, {"search": "ADD"}).json() == [
        {"key": "tests.add", "occurrences": 2, "latest_run": str(run.id)}
    ]
    assert api.get(url).json() == []
    assert api.get(url, {"search": "x" * 256}).status_code == 400
    student = get_user_model().objects.create_user(username="reader")
    Membership.objects.create(tenant=tenant, user=student, role=Role.STUDENT)
    api.force_authenticate(user=student)
    assert api.get(url, {"search": "add"}).status_code == 403


def test_grading_retries_do_not_create_more_attempts_or_runs(api, assignment):
    from uuid import uuid4

    token = uuid4().hex
    data = {
        "assignment": assignment.slug,
        "learner_name": "Lin",
        "files": [{"path": "answer.txt", "content": "Original answer"}],
        "auto_evaluate": False,
        "grading_request_id": token,
    }
    url = "/api/v1/submissions/"
    submitted = api.post(url, data, format="json")
    assert submitted.status_code == 201, submitted.content
    first = submitted.json()["submission"]
    retried = api.post(url, data, format="json").json()["submission"]
    assert retried["id"] == first["id"]
    assert retried["attempt"] == first["attempt"] == 1
    assert retried["assets"] == first["assets"]
    assert Submission.objects.filter(assignment=assignment).count() == 1
    data["files"][0]["content"] = "A different answer"
    assert api.post(url, data, format="json").status_code == 400

    url = "/api/v1/runs/"
    body = {
        "submission": first["id"],
        "grading_request_id": token,
        "options": {"judges": ["heuristic"], "test_suite_ids": []},
    }
    accepted = api.post(url, body, format="json")
    assert accepted.status_code == 202, accepted.content
    retry = api.post(url, body, format="json")
    assert retry.status_code == 202, retry.content
    assert retry.json()["run"]["id"] == accepted.json()["run"]["id"]
    assert EvaluationRun.objects.filter(submission_id=first["id"]).count() == 1
    body["options"]["seed"] = 99
    assert api.post(url, body, format="json").status_code == 400


def test_execute_only_cannot_skip_instructor_suites(tenant, submission):
    from gradellm.tenancy.services import issue_api_key

    _, raw = issue_api_key(tenant=tenant, name="runner", scopes=["run.execute"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    url = "/api/v1/runs/"
    for options in [
        {"test_suite_ids": []},
        {"exclude_workers": ["tests.defined"]},
        {"workers": ["judge.panel"]},
    ]:
        body = {"submission": str(submission.pk), "options": options}
        assert client.post(url, body, format="json").status_code == 403
    assert not EvaluationRun.objects.filter(submission=submission).exists()
    response = client.post(url, {"submission": str(submission.pk)}, format="json")
    assert response.status_code == 202, response.content
    assert "test_suite_ids" not in response.json()["run"]["options"]


def test_students_cannot_request_instructor_retry_or_grading_options(tenant, assignment):
    from uuid import uuid4

    user = get_user_model().objects.create_user(username="student")
    Membership.objects.create(tenant=tenant, user=user, role=Role.STUDENT)
    client = APIClient()
    client.force_authenticate(user=user)
    url = f"/api/v1/assignments/{assignment.id}/grading-options/"
    assert client.get(url, {"rubric": assignment.default_rubric_id}).status_code == 403
    response = client.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "files": [{"path": "answer.txt", "content": "Answer"}],
            "grading_request_id": uuid4().hex,
            "auto_evaluate": False,
        },
        format="json",
    )
    assert response.status_code == 403
    assert not Submission.objects.filter(assignment=assignment).exists()
