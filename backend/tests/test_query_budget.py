from __future__ import annotations

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant):
    from django.contrib.auth import get_user_model

    from gradellm.tenancy.models import Membership, Role

    user = get_user_model().objects.create_user(username="n1", password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user=user)
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def make_runs(tenant, assignment, rubric, n):
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.submissions.models import Learner
    from gradellm.submissions.services import IncomingFile, ingest_submission

    for i in range(n):
        learner = Learner.objects.create(tenant=tenant, display_name=f"L{i}")
        sub = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[IncomingFile(path=f"a{i}.py", data=b"x = 1\n")],
        )
        EvaluationRun.objects.create(tenant=tenant, submission=sub, rubric=rubric)


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/runs/",
        "/api/v1/submissions/",
        "/api/v1/learners/",
        "/api/v1/assignments/",
        "/api/v1/rubrics/",
        "/api/v1/test-suites/",
        "/api/v1/graders/",
        "/api/v1/connections/",
        "/api/v1/audit/",
    ],
)
def test_query_count_does_not_grow_with_rows(api, tenant, assignment, rubric, path):
    make_runs(tenant, assignment, rubric, 2)
    with CaptureQueriesContext(connection) as few:
        api.get(path)
    make_runs(tenant, assignment, rubric, 8)
    with CaptureQueriesContext(connection) as many:
        api.get(path)
    growth = len(many) - len(few)
    assert growth <= 1, (
        f"{path}: {len(few)} queries for 2 rows, {len(many)} for 10 "
        f"(+{growth}) - this is an N+1"
    )
