from __future__ import annotations

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from gradellm.evaluation.models import EvaluationRun
from gradellm.submissions.models import Asset, Learner, Submission
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant):
    _, token = issue_api_key(tenant=tenant, name="directory", scopes=["*"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


def test_numbered_pages_break_name_ties_with_id(api, tenant):
    rows = Learner.objects.bulk_create(
        [Learner(tenant=tenant, display_name="Alex") for _ in range(7)]
    )
    ids = []
    for page in (1, 2, 3):
        body = api.get(
            "/api/v1/learners/",
            {"ordering": "display_name", "page_size": 3, "page": page},
        ).json()
        assert body["count"] == len(rows)
        ids.extend(item["id"] for item in body["results"])
    assert ids == sorted(str(row.pk) for row in rows)


@pytest.mark.parametrize("ordering", ["id", "-id"])
def test_cursor_walk_has_no_count_or_offset_and_keeps_scope(api, tenant, ordering):
    other = Tenant.objects.create(slug="another", name="Another school")
    Learner.objects.create(tenant=other, display_name="Same name")
    Learner.objects.create(tenant=tenant, display_name="Unrelated")
    rows = Learner.objects.bulk_create(
        [Learner(tenant=tenant, display_name="Same name") for _ in range(11)]
    )
    url = f"/api/v1/learners/?pagination=cursor&search=same&limit=4&ordering={ordering}"
    ids = []
    with CaptureQueriesContext(connection) as queries:
        for _ in range(3):
            response = api.get(url)
            assert response.status_code == 200, response.content
            body = response.json()
            assert "count" not in body
            assert len(body["results"]) <= 4
            ids.extend(item["id"] for item in body["results"])
            url = body["next"]
        assert url is None
        previous = api.get(body["previous"]).json()
    assert ids == sorted((str(row.pk) for row in rows), reverse=ordering == "-id")
    assert [item["id"] for item in previous["results"]] == ids[4:8]
    reads = [
        query["sql"].upper() for query in queries if Learner._meta.db_table in query["sql"]
    ]
    assert len(reads) == 4
    assert all("COUNT(" not in sql and " OFFSET " not in sql for sql in reads)


def test_cursor_caps_large_pages_and_rejects_incompatible_ordering(api, tenant):
    Learner.objects.bulk_create(
        [Learner(tenant=tenant, display_name="Large course") for _ in range(201)]
    )
    url = "/api/v1/learners/?pagination=cursor"
    body = api.get(url + "&page_size=999999").json()
    assert len(body["results"]) == 200
    assert len(api.get(body["next"]).json()["results"]) == 1
    assert api.get(url + "&ordering=display_name").status_code == 400
    assert api.get(url + "&page=4").status_code == 400
    assert api.get(url + "&cursor=invalid").status_code in (400, 404)


def test_submission_pages_only_read_file_metadata(api, submission):
    with CaptureQueriesContext(connection) as queries:
        response = api.get(
            "/api/v1/submissions/",
            {"pagination": "cursor", "search": "Ada inventory.py", "page_size": 8},
        )
    assert response.status_code == 200, response.content
    (row,) = response.json()["results"]
    assert row["id"] == str(submission.pk)
    assert row["learner"]["display_name"] == "Ada Lovelace"
    assert row["asset_count"] == len(row["assets"]) == 2
    assert {item["path"] for item in row["assets"]} == {"README.md", "src/inventory.py"}
    assert all(item["content_hash"] for item in row["assets"])
    reads = [query["sql"] for query in queries if Asset._meta.db_table in query["sql"]]
    assert reads
    assert all("text_content" not in sql and "storage_key" not in sql for sql in reads)
    assert not any("instructions" in query["sql"] for query in queries)


def test_ungraded_cursor_excludes_every_attempt_with_a_run(
    api, tenant, assignment, rubric, submission
):
    for status in ("failed", "completed"):
        EvaluationRun.objects.create(
            tenant=tenant, submission=submission, rubric=rubric, status=status
        )
    untouched = Submission.objects.create(tenant=tenant, assignment=assignment)
    url = "/api/v1/submissions/?pagination=cursor&latest_status="
    ungraded = api.get(url + "ungraded").json()["results"]
    assert [(row["id"], row["latest_status"]) for row in ungraded] == [
        (str(untouched.id), None)
    ]
    assert api.get(url + "failed").json()["results"] == []
    completed = api.get(url + "completed").json()["results"]
    assert [(row["id"], row["latest_status"]) for row in completed] == [
        (str(submission.id), "completed")
    ]
