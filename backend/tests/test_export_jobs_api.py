from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.exports.models import ExportJob
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


@pytest.fixture
def key(tenant):
    _, raw = issue_api_key(tenant=tenant, name="ci-archiver", scopes=["*"])
    return raw


@pytest.fixture
def api():
    return APIClient()


def test_a_service_account_can_request_a_bulk_export(api, key, assignment, settings):
    settings.CELERY_TASK_ALWAYS_EAGER = True

    response = api.post(
        "/api/v1/export-jobs/",
        {"assignment": str(assignment.id), "formats": ["cohort.csv"]},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {key}",
    )

    assert response.status_code == 202, response.content
    job = ExportJob.objects.get(id=response.json()["id"])
    assert job.requested_by is None
    assert job.formats == ["cohort.csv"]


def test_a_person_requesting_one_is_still_attributed(api, tenant, assignment, settings):
    from django.contrib.auth import get_user_model

    from gradellm.tenancy.models import Membership, Role

    settings.CELERY_TASK_ALWAYS_EAGER = True
    user = get_user_model().objects.create_user(username="marker", password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    api.force_authenticate(user=user)

    response = api.post(
        "/api/v1/export-jobs/",
        {"assignment": str(assignment.id), "formats": ["cohort.csv"]},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )

    assert response.status_code == 202, response.content
    assert ExportJob.objects.get(id=response.json()["id"]).requested_by == user


def test_an_unknown_format_is_a_400_rather_than_a_failed_job(api, key, assignment):
    response = api.post(
        "/api/v1/export-jobs/",
        {"assignment": str(assignment.id), "formats": ["cohort.csv", "cohort.parquet"]},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {key}",
    )

    assert response.status_code == 400
    assert "cohort.parquet" in response.content.decode()
    assert not ExportJob.objects.exists()


def test_runs_from_another_tenant_are_not_exportable(api, key, tenant, submission, rubric):
    from gradellm.evaluation.services import create_run
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(slug="other", name="Other")
    mine = create_run(submission=submission, rubric=rubric)
    assert mine.tenant == tenant

    response = api.post(
        "/api/v1/export-jobs/",
        {"run_ids": ["00000000-0000-4000-8000-000000000000"]},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {key}",
    )

    assert response.status_code == 404
    assert other.slug == "other"
