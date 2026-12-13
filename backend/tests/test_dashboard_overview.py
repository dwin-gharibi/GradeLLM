from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock, patch

import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from gradellm.analytics import overview, services
from gradellm.evaluation.models import EvaluationRun
from gradellm.scoring.models import Grade
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key


@pytest.mark.django_db
@pytest.mark.parametrize(
    "scores",
    [
        [],
        [100],
        [-1, 0, 9.99, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 102],
        [77.25, 0, 13.5, 80, 81],
    ],
)
def test_grade_summary_matches_reference_in_one_query(tenant, submission, rubric, scores):
    for index, score in enumerate(scores):
        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        Grade.objects.create(
            tenant=tenant,
            run=run,
            percentage=score,
            letter=("", "A+", "B", "Fail")[index % 4],
            confidence=0.75 if index % 2 else 0.25,
            passed=score >= 60,
            needs_human_review=index % 3 == 0,
        )
    grades = Grade.objects.filter(tenant=tenant)
    expected = services._python_grade_summary(grades)
    with CaptureQueriesContext(connection) as queries:
        result = services._grade_summary(grades)
    assert len(queries) == 1
    if connection.vendor == "postgresql":
        assert "PERCENTILE_CONT" in queries[0]["sql"].upper()
    assert result == expected
    assert result["graded"] == len(scores)
    assert result["score_histogram"] == services.score_histogram(tenant)
    assert sum(row["count"] for row in result["score_histogram"]) == len(scores)
    if len(scores) == 14:
        assert [row["count"] for row in result["score_histogram"]] == [3, *([1] * 8), 3]
        assert result["median_percentage"] == 45


def _client(tenant, scope="analytics.read"):
    _, token = issue_api_key(tenant=tenant, name="dashboard", scopes=[scope])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.mark.django_db(transaction=True)
def test_overview_cache_stays_behind_permissions_and_outside_assignment_views(
    tenant, submission, rubric
):
    other = Tenant.objects.create(slug="second-school", name="Another school")
    EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    client = _client(tenant)
    url = "/api/v1/analytics/"
    with patch.object(overview, "tenant_overview", wraps=services.tenant_overview) as build:
        first = client.get(url).json()
        assert first["runs"] == 1
        assert _client(tenant).get(url).json() == first
        assert _client(tenant, "submission.read").get(url).status_code == 403
        assert _client(other).get(url).json()["runs"] == 0
        assert build.call_count == 2
        assignment = client.get(url, {"assignment": submission.assignment_id}).json()
        assert assignment["assignment"] == submission.assignment.slug
        assert build.call_count == 2


@pytest.mark.django_db(transaction=True)
def test_expired_overview_refreshes_and_uncommitted_changes_are_never_published(
    tenant, submission, rubric
):
    assert overview.cached_tenant_overview(tenant)["runs"] == 0
    with transaction.atomic():
        EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        assert overview.cached_tenant_overview(tenant)["runs"] == 1
        transaction.set_rollback(True)
    assert overview.cached_tenant_overview(tenant)["runs"] == 0
    EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    later = time.time() + overview.FRESH_SECONDS + 1
    with (
        patch("time.time", return_value=later),
        patch.object(overview, "time", return_value=later),
    ):
        assert overview.cached_tenant_overview(tenant)["runs"] == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_cold_requests_share_the_first_result(tenant, monkeypatch):
    building = Event()
    waiting = Event()

    def slow_build(_tenant):
        building.set()
        assert waiting.wait(timeout=5)
        return {"graded": 12}

    build = Mock(side_effect=slow_build)
    monkeypatch.setattr(overview, "tenant_overview", build)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(overview.cached_tenant_overview, tenant)
        assert building.wait(timeout=5)

        def wait_for_owner(_delay):
            waiting.set()
            first.result(timeout=5)

        monkeypatch.setattr(overview, "sleep", wait_for_owner)
        second = overview.cached_tenant_overview(tenant)
        assert second == first.result(timeout=5) == {"graded": 12}
    build.assert_called_once_with(tenant)


@pytest.mark.django_db(transaction=True)
def test_failed_cache_reads_leave_the_live_overview_available(tenant, monkeypatch):
    monkeypatch.setattr(overview, "cache", Mock(get=Mock(side_effect=OSError)))
    assert overview.cached_tenant_overview(tenant) == services.tenant_overview(tenant)
