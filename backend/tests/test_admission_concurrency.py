import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from django.db import connection, connections, transaction
from rest_framework.test import APIClient

from gradellm import actions
from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.services import brief_revision
from gradellm.scoring.models import CriterionScore, Grade
from gradellm.submissions.models import Assignment
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.tenancy.services import issue_api_key

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="PostgreSQL row locks"),
]


def _wait_for_contention():
    deadline = time.monotonic() + 10
    with connection.cursor() as cursor:
        while time.monotonic() < deadline:
            cursor.execute(
                "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE NOT granted "
                "AND pg_backend_pid() = ANY(pg_blocking_pids(pid)))"
            )
            if cursor.fetchone()[0]:
                return
            time.sleep(0.02)
    pytest.fail("The competing request did not wait for the locked row")


def _post(key, url, body):
    try:
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer " + key)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout='15s'")
            response = client.post(url, body, format="json")
            transaction.set_rollback(True)
        return response.status_code, response.json()
    finally:
        connections.close_all()


def test_import_rechecks_points_after_a_concurrent_override(tenant, submission, rubric):
    _, key = issue_api_key(tenant=tenant, name="import", scopes=["*"])
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=RunStatus.COMPLETED
    )
    grade = Grade.objects.create(tenant=tenant, run=run, total_points=10, max_points=40)
    score = CriterionScore.objects.create(
        tenant=tenant,
        run=run,
        criterion=rubric.criteria.get(key="correctness"),
        points=10,
        max_points=40,
    )
    row = {
        "run_id": str(run.pk),
        "criterion": "correctness",
        "original_points": 10,
        "points": 21,
        "reason": "Simultaneous spreadsheet update",
    }
    body = {"apply": True, "format": "json", "content": json.dumps([row])}
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Grade.objects.select_for_update().get(pk=grade.pk)
            pending = pool.submit(_post, key, "/api/v1/exports/transfer/grades/", body)
            _wait_for_contention()
            actions.override(
                run=run,
                actor=None,
                criterion_key="correctness",
                points=16,
                reason="Manual review of the new evidence",
            )
        status, result = pending.result(timeout=20)
    score.refresh_from_db()
    assert score.points == 16
    assert status == 200 and not result["valid"]
    assert result["errors"][0]["field"] == "original_points"


def test_grading_refuses_attempt_replaced_during_admission(tenant, learner, assignment, rubric):
    _, key = issue_api_key(tenant=tenant, name="admission", scopes=["*"])

    def receive(data):
        return ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            source="canvas",
            external_ref="stable",
            files=[IncomingFile(path="answer.txt", data=data)],
        )

    saved = receive(b"Initial answer")
    body = {
        "submission": str(saved.pk),
        "rubric": str(rubric.pk),
        "grading_request_id": uuid4().hex,
        "reviewed_attempt": saved.attempt,
        "reviewed_brief": brief_revision(assignment, rubric),
    }
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            Assignment.objects.select_for_update().get(pk=assignment.pk)
            pending = pool.submit(_post, key, "/api/v1/runs/", body)
            _wait_for_contention()
            replacement = receive(b"Replacement answer")
        status, result = pending.result(timeout=20)
    assert saved.pk == replacement.pk and saved.attempt < replacement.attempt
    assert status == 400 and "attempt" in result["detail"]
    assert not saved.runs.exists()
