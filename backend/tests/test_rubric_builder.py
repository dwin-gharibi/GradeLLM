from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from gradellm.api.views import RubricViewSet
from gradellm.core.exceptions import ConfigurationError
from gradellm.evaluation.services import create_run
from gradellm.rubrics.models import Rubric
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.testing.models import TestSuite

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant):
    user = get_user_model().objects.create_user(username="rubric-author")
    Membership.objects.create(user=user, tenant=tenant, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user=user)
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def test_draft_patch_keeps_existing_ids_and_recomputes_fingerprint(api, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    initial = api.get(path).json()
    assert initial["has_runs"] is False
    criteria = initial["criteria"]
    original = criteria[0]
    original["score_anchors"] = [{"score": 40, "rationale": "Everything works."}]
    original["checks"][0]["penalty"] = 5
    original["order"] = 1
    criteria[1]["order"] = 0
    response = api.patch(path, {"criteria": criteria}, format="json")
    assert response.status_code == 200, response.content
    result = response.json()
    assert result["criteria"][1] == original
    assert result["fingerprint"] != initial["fingerprint"]
    assert api.get(path).json() == result
    assert rubric.versions.count() == 0


def test_new_version_keeps_source_intact_and_scopes_nested_data(api, tenant, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    other = Tenant.objects.create(name="Other", slug="other")
    rubric.is_locked = True
    rubric.save()
    first = api.get(path).json()
    row = first["criteria"][0]
    payload = {
        "slug": "ignore-me",
        "tenant": str(other.pk),
        "review_confidence_threshold": 0.8,
        "review_disagreement_threshold": 0.1,
        "grade_bands": [["Pass", 0.5], ["Fail", 0]],
        "criteria": [{**row, "weight": 100, "title": "New criterion", "tenant": str(other.pk)}],
    }
    response = api.post(path + "versions/", payload, format="json")
    assert response.status_code == 201, response.content
    data = response.json()
    assert data["version"] == 2
    assert data["slug"] == rubric.slug
    assert data["review_confidence_threshold"] == 0.8
    assert data["review_disagreement_threshold"] == 0.1
    assert data["grade_bands"] == payload["grade_bands"]
    assert data["fingerprint"] != first["fingerprint"]
    clone = Rubric.objects.get(pk=data["id"], tenant=tenant, parent=rubric)
    criterion = clone.criteria.get()
    assert criterion.tenant == tenant
    assert criterion.title == "New criterion"
    assert criterion.checks.get().tenant == tenant
    assert str(criterion.pk) != row["id"]
    assert api.get(path).json() == first
    assert api.patch(path, payload, format="json").status_code == 400


def test_invalid_nested_data_never_changes_a_draft_or_creates_a_version(api, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    initial = api.get(path).json()
    row = {**initial["criteria"][0], "weight": 50}
    payload = {"title": "Must not persist", "criteria": [row, row]}
    assert api.patch(path, payload, format="json").status_code == 400
    assert api.post(path + "versions/", payload, format="json").status_code == 400
    assert api.get(path).json() == initial
    assert rubric.versions.count() == 0


def test_rubric_creation_validates_grades_and_duplicate_slugs(api):
    payload = {
        "slug": "research",
        "title": "Research skills",
        "criteria": [
            {
                "key": "sources",
                "title": "Sources",
                "weight": 100,
                "modality_weights": {"judge": 1},
                "checks": [{"key": "read", "check_type": "judge"}],
            }
        ],
    }
    path = "/api/v1/rubrics/"
    malformed = {**payload, "grade_bands": [["Pass", 60]]}
    assert api.post(path, malformed, format="json").status_code == 400
    created = api.post(path, payload, format="json")
    assert created.status_code == 201, created.content
    assert created.json()["criteria"][0]["checks"][0]["key"] == "read"
    assert api.post(path, payload, format="json").status_code == 400


def test_totals_are_validated_against_inherited_criteria(api, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    initial = api.get(path).json()
    row = {"key": "correctness", "title": "Correctness"}
    for data in ({"total_points": 80}, {"total_points": 10, "criteria": [row]}):
        assert api.patch(path, data, format="json").status_code == 400
        assert api.post(path + "versions/", data, format="json").status_code == 400
    assert api.get(path).json() == initial
    assert not rubric.versions.exists()

    rows = [{"key": item["key"], "title": item["title"]} for item in initial["criteria"]]
    rows[0]["title"] = "Functionality"
    result = api.patch(path, {"criteria": rows}, format="json")
    assert result.status_code == 200, result.content
    initial["criteria"][0]["title"] = "Functionality"
    assert result.json()["criteria"] == initial["criteria"]

    version = api.post(path + "versions/", {"criteria": rows}, format="json")
    assert version.status_code == 201, version.content
    assert version.json()["total_weight"] == 100
    assert version.json()["criteria"][0]["checks"][0]["penalty"] == 10


def test_run_admission_reloads_the_current_rubric(api, rubric, submission):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    saved = api.patch(path, {"pass_threshold": 0.8}, format="json")
    assert saved.status_code == 200, saved.content
    assert rubric.fingerprint != saved.json()["fingerprint"]
    run = create_run(submission=submission, rubric=rubric)
    assert run.rubric.fingerprint == saved.json()["fingerprint"]
    assert run.rubric.pass_threshold == 0.8


def test_default_rubric_deletion_locks_assignments_before_the_rubric(api, rubric, assignment):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from gradellm.submissions.models import Assignment

    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row locks")
    with CaptureQueriesContext(connection) as queries:
        response = api.delete(f"/api/v1/rubrics/{rubric.pk}/")
    assert response.status_code == 204
    locked = [
        model
        for query in queries
        if "FOR UPDATE" in query["sql"] or "FOR NO KEY UPDATE" in query["sql"]
        for model in (Assignment, Rubric)
        if f'FROM "{model._meta.db_table}"' in query["sql"]
    ]
    assert locked[:2] == [Assignment, Rubric]
    assignment.refresh_from_db()
    assert assignment.default_rubric_id is None


def test_deleted_draft_cannot_be_admitted_from_a_stale_reference(api, rubric, submission):
    assert api.delete(f"/api/v1/rubrics/{rubric.pk}/").status_code == 204
    with pytest.raises(ConfigurationError, match="no longer available"):
        create_run(submission=submission, rubric=rubric)
    assert not submission.runs.exists()


def test_used_rubric_is_protected_even_with_a_stale_annotation(
    api, rubric, submission, monkeypatch
):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    create_run(submission=submission, rubric=rubric)
    get_object = RubricViewSet.get_object

    def stale_snapshot(view):
        obj = get_object(view)
        obj.has_runs = False
        return obj

    monkeypatch.setattr(RubricViewSet, "get_object", stale_snapshot)
    assert api.patch(path, {"title": "Unsafe"}, format="json").status_code == 400
    assert api.delete(path).status_code == 400
    assert Rubric.objects.get(pk=rubric.pk).title == rubric.title


def test_locked_and_historical_versions_cannot_be_deleted(api, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    rubric.is_locked = True
    rubric.save()
    assert api.delete(path).status_code == 400
    rubric.is_locked = False
    rubric.save()
    assert api.post(path + "versions/", {}, format="json").status_code == 201
    assert api.patch(path, {"title": "Unsafe"}, format="json").status_code == 400
    assert api.delete(path).status_code == 400
    assert Rubric.objects.filter(pk=rubric.pk).exists()


def test_linked_suites_are_disclosed_and_stay_on_the_source_version(api, tenant, rubric):
    path = f"/api/v1/rubrics/{rubric.pk}/"
    suite = TestSuite.objects.create(tenant=tenant, rubric=rubric, slug="unit", title="Unit")
    assert api.get(path).json()["has_rubric_tests"] is True
    assert api.delete(path).status_code == 400
    result = api.post(path + "versions/", {}, format="json")
    assert result.status_code == 201, result.content
    assert result.json()["has_rubric_tests"] is False
    assert TestSuite.objects.get(pk=suite.pk).rubric_id == rubric.pk
    assert not TestSuite.objects.filter(rubric_id=result.json()["id"]).exists()
