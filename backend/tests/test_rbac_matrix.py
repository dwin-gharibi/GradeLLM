from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from gradellm.rubrics.models import Rubric
from gradellm.submissions.models import Assignment, Learner, Submission
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


def _client_for(tenant: Tenant, role: str, name: str) -> tuple[APIClient, object]:
    user = get_user_model().objects.create_user(
        username=name, email=f"{name}@example.edu", password="a-long-enough-password"
    )
    Membership.objects.create(tenant=tenant, user=user, role=role)
    token = str(RefreshToken.for_user(user).access_token)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}", HTTP_X_TENANT=tenant.slug)
    return client, user


@pytest.mark.parametrize("role", [Role.STUDENT, Role.VIEWER, Role.GRADER])
def test_non_writers_cannot_mutate_assignments_learners_rubrics_or_rulesets(tenant, role):
    client, _ = _client_for(tenant, role, f"u_{role}_nw")
    assert (
        client.post(
            "/api/v1/assignments/", {"slug": "a1", "title": "A1"}, format="json"
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/learners/", {"display_name": "L1", "email": "l1@x.edu"}, format="json"
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/rubrics/", {"slug": "r1", "title": "R1"}, format="json"
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/rule-sets/", {"slug": "rs1", "title": "RS1", "rules": []}, format="json"
        ).status_code
        == 403
    )


def test_student_cannot_read_rubrics_analytics_flags_or_execute_runs(
    tenant, assignment, rubric
):
    student_client, _ = _client_for(tenant, Role.STUDENT, "student_1")
    assignments = student_client.get("/api/v1/assignments/")
    assert assignments.status_code == 200
    assert assignment.slug in {row["slug"] for row in assignments.json()["results"]}
    assert student_client.get("/api/v1/rubrics/").status_code == 403
    assert student_client.get("/api/v1/analytics/judges/").status_code == 403
    assert student_client.get("/api/v1/stats/").status_code == 403
    assert student_client.get("/api/v1/configuration/flags/").status_code == 403
    assert student_client.get("/api/v1/exports/formats/").status_code == 403

    sub_resp = student_client.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "learner_email": "student_1@example.edu",
            "files": [{"path": "main.py", "content": "print(1)"}],
            "auto_evaluate": True,
        },
        format="json",
    )
    assert sub_resp.status_code == 201
    assert sub_resp.json()["evaluation"]["started"] is False
    assert (
        student_client.post(
            "/api/v1/runs/", {"submission": sub_resp.json()["submission"]["id"]}, format="json"
        ).status_code
        == 403
    )


def test_student_read_own_filters_submissions_and_runs(tenant, assignment, rubric):
    s1_client, u1 = _client_for(tenant, Role.STUDENT, "s_own_1")
    s2_client, u2 = _client_for(tenant, Role.STUDENT, "s_own_2")
    l1 = Learner.objects.create(tenant=tenant, user=u1, display_name="S1", email=u1.email)
    l2 = Learner.objects.create(tenant=tenant, user=u2, display_name="S2", email=u2.email)
    sub1 = Submission.objects.create(
        tenant=tenant, assignment=assignment, learner=l1, source="upload"
    )
    sub2 = Submission.objects.create(
        tenant=tenant, assignment=assignment, learner=l2, source="upload"
    )

    listed = s1_client.get("/api/v1/submissions/").json()
    ids = [item["id"] for item in listed.get("results", listed)]
    assert str(sub1.id) in ids
    assert str(sub2.id) not in ids

    assert s2_client.get(f"/api/v1/submissions/{sub1.id}/").status_code == 404


def test_admin_cannot_escalate_via_extra_permissions_or_virtual_key_wildcard(tenant):
    admin_client, _ = _client_for(tenant, Role.ADMIN, "admin_esc")

    r1 = admin_client.post(
        "/api/v1/members/",
        {"email": "helper@example.edu", "role": "viewer", "extra_permissions": ["*"]},
        format="json",
    )
    assert r1.status_code == 403

    r2 = admin_client.post(
        "/api/v1/spend/keys/",
        {"owner": "admin", "name": "esc", "scopes": ["*"]},
        format="json",
    )
    assert r2.status_code == 403


def test_cross_tenant_fk_idor_is_blocked(tenant):
    other = Tenant.objects.create(slug="other-idor", name="Other")
    other_rubric = Rubric.objects.create(tenant=other, slug="secret-rubric", title="Secret")
    other_assignment = Assignment.objects.create(
        tenant=other, slug="secret-asgn", title="Secret"
    )
    other_learner = Learner.objects.create(
        tenant=other, display_name="Secret", email="sec@other.edu"
    )

    owner_client, _ = _client_for(tenant, Role.OWNER, "owner_idor")

    assert (
        owner_client.post(
            "/api/v1/assignments/",
            {"slug": "x", "title": "X", "default_rubric": str(other_rubric.id)},
            format="json",
        ).status_code
        == 400
    )
    assert (
        owner_client.post(
            "/api/v1/scoreboards/",
            {"slug": "sb", "title": "SB", "assignments": [str(other_assignment.id)]},
            format="json",
        ).status_code
        == 400
    )
    assert (
        owner_client.post(
            "/api/v1/test-suites/",
            {
                "slug": "ts",
                "title": "TS",
                "assignment": str(other_assignment.id),
                "runtime": "python",
                "cases": [],
            },
            format="json",
        ).status_code
        == 400
    )
    assert (
        owner_client.post(
            "/api/v1/participant-links/",
            {"learner": str(other_learner.id)},
            format="json",
        ).status_code
        == 400
    )


def test_zero_scope_api_key_cannot_read_or_write(tenant):
    _, raw_key = issue_api_key(tenant=tenant, name="empty-scopes", scopes=[])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_key}")
    assert client.get("/api/v1/assignments/").status_code == 403
    assert client.get("/api/v1/stats/").status_code == 403
