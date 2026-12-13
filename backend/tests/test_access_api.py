from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from gradellm.tenancy.models import ApiKey, AuditLog, Membership, Role

pytestmark = pytest.mark.django_db


def _member(tenant, role, username):
    user = get_user_model().objects.create_user(
        username=username, email=f"{username}@example.edu", password="x" * 20
    )
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def owner(api, tenant):
    user = _member(tenant, Role.OWNER, "the-owner")
    api.force_authenticate(user=user)
    api.credentials(HTTP_X_TENANT=tenant.slug)
    return user


def test_an_owner_can_add_a_member_by_email(api, owner, tenant):
    response = api.post(
        "/api/v1/members/",
        {"email": "new.marker@example.edu", "role": Role.GRADER},
        format="json",
    )

    assert response.status_code == 201, response.content
    assert Membership.objects.filter(tenant=tenant, role=Role.GRADER).exists()


def test_a_new_member_gets_an_account_that_cannot_be_signed_into_with_a_password(api, owner):
    api.post(
        "/api/v1/members/",
        {"email": "invited@example.edu", "role": Role.VIEWER},
        format="json",
    )

    user = get_user_model().objects.get(email="invited@example.edu")
    assert not user.has_usable_password()


def test_the_response_says_what_the_role_actually_permits(api, owner):
    body = api.post(
        "/api/v1/members/",
        {"email": "grader@example.edu", "role": Role.GRADER},
        format="json",
    ).json()

    assert "run.override" in body["permissions"]
    assert "tenant.manage" not in body["permissions"]


def test_the_same_person_cannot_be_added_twice(api, owner, tenant):
    body = {"email": "twice@example.edu", "role": Role.VIEWER}
    api.post("/api/v1/members/", body, format="json")

    response = api.post("/api/v1/members/", body, format="json")

    assert response.status_code == 400
    assert "already a member" in response.content.decode()


def test_nobody_can_grant_a_role_above_their_own(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.ADMIN, "an-admin"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    response = api.post(
        "/api/v1/members/",
        {"email": "puppet@example.edu", "role": Role.OWNER},
        format="json",
    )

    assert response.status_code == 403
    assert "authority" in response.content.decode()


def test_an_admin_can_still_grant_roles_at_or_below_their_own(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.ADMIN, "an-admin"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    assert (
        api.post(
            "/api/v1/members/",
            {"email": "teacher@example.edu", "role": Role.INSTRUCTOR},
            format="json",
        ).status_code
        == 201
    )


def test_the_last_owner_cannot_be_demoted(api, owner, tenant):
    membership = Membership.objects.get(tenant=tenant, user=owner)

    response = api.patch(
        f"/api/v1/members/{membership.id}/", {"role": Role.ADMIN}, format="json"
    )

    assert response.status_code == 400
    assert "only owner" in response.content.decode()
    membership.refresh_from_db()
    assert membership.role == Role.OWNER


def test_the_last_owner_cannot_be_removed(api, owner, tenant):
    membership = Membership.objects.get(tenant=tenant, user=owner)

    assert api.delete(f"/api/v1/members/{membership.id}/").status_code == 400
    assert Membership.objects.filter(pk=membership.pk).exists()


def test_an_owner_can_be_demoted_once_there_is_another(api, owner, tenant):
    api.post(
        "/api/v1/members/",
        {"email": "second.owner@example.edu", "role": Role.OWNER},
        format="json",
    )
    membership = Membership.objects.get(tenant=tenant, user=owner)

    assert (
        api.patch(
            f"/api/v1/members/{membership.id}/", {"role": Role.ADMIN}, format="json"
        ).status_code
        == 200
    )


def test_an_instructor_cannot_see_the_member_list_at_all(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.INSTRUCTOR, "teacher"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    assert api.get("/api/v1/members/").status_code == 403


def test_members_of_another_tenant_are_not_listed(api, owner, tenant):
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(slug="rival", name="Rival")
    _member(other, Role.OWNER, "their-owner")

    emails = {row["email"] for row in api.get("/api/v1/members/").json()["results"]}
    assert "their-owner@example.edu" not in emails


def test_every_change_is_audited(api, owner, tenant):
    api.post(
        "/api/v1/members/",
        {"email": "audited@example.edu", "role": Role.VIEWER},
        format="json",
    )

    entry = AuditLog.objects.get(tenant=tenant, action="tenant.member.added")
    assert entry.payload["email"] == "audited@example.edu"
    assert entry.actor == owner


def test_issuing_a_key_returns_its_secret_once(api, owner):
    response = api.post(
        "/api/v1/api-keys/", {"name": "ci", "scopes": ["run.read"]}, format="json"
    )

    assert response.status_code == 201, response.content
    body = response.json()
    assert body["secret"].startswith("glm_")
    assert "only time" in body["warning"]


def test_the_secret_is_never_readable_afterwards(api, owner):
    created = api.post("/api/v1/api-keys/", {"name": "ci"}, format="json").json()
    secret = created["secret"]

    row = api.get("/api/v1/api-keys/").json()["results"][0]

    assert secret not in api.get("/api/v1/api-keys/").content.decode()
    assert secret.startswith(row["prefix"])
    assert len(row["prefix"]) < len(secret) / 2


def test_only_an_owner_may_issue_an_unrestricted_key(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.ADMIN, "an-admin"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    response = api.post("/api/v1/api-keys/", {"name": "god", "scopes": ["*"]}, format="json")

    assert response.status_code == 403
    assert not ApiKey.objects.filter(name="god").exists()


def test_an_expiry_in_the_past_is_refused(api, owner):
    response = api.post(
        "/api/v1/api-keys/",
        {"name": "dead", "expires_at": "2020-01-01T00:00:00Z"},
        format="json",
    )

    assert response.status_code == 400
    assert "past" in response.content.decode()


def test_rotating_keeps_the_key_and_changes_the_secret(api, owner):
    created = api.post("/api/v1/api-keys/", {"name": "ci"}, format="json").json()

    rotated = api.post(f"/api/v1/api-keys/{created['key']['id']}/rotate/").json()

    assert rotated["key"]["id"] == created["key"]["id"], "rotation must keep the record"
    assert rotated["secret"] != created["secret"]


def test_the_old_secret_stops_working_immediately(api, owner, tenant):
    from gradellm.tenancy.services import resolve_api_key

    created = api.post("/api/v1/api-keys/", {"name": "ci"}, format="json").json()
    api.post(f"/api/v1/api-keys/{created['key']['id']}/rotate/")

    assert resolve_api_key(created["secret"]) is None


def test_deleting_revokes_rather_than_erases(api, owner):
    created = api.post("/api/v1/api-keys/", {"name": "ci"}, format="json").json()

    api.delete(f"/api/v1/api-keys/{created['key']['id']}/")

    record = ApiKey.objects.get(id=created["key"]["id"])
    assert record.revoked_at is not None
    assert record.is_active is False


def test_the_role_catalogue_comes_from_the_enforcing_table(api, owner):
    body = api.get("/api/v1/roles/").json()

    by_value = {role["value"]: role for role in body["roles"]}
    assert by_value["owner"]["unrestricted"] is True
    assert "run.override" in by_value["grader"]["permissions"]
    assert by_value["viewer"]["rank"] < by_value["admin"]["rank"]


def test_the_catalogue_tells_a_caller_what_they_may_grant(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.INSTRUCTOR, "teacher"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    assert api.get("/api/v1/roles/").json()["your_rank"] == 3


def test_the_audit_log_is_readable(api, owner, tenant):
    api.post(
        "/api/v1/members/", {"email": "seen@example.edu", "role": Role.VIEWER}, format="json"
    )

    body = api.get("/api/v1/audit/").json()

    assert body["count"] >= 1
    entry = body["results"][0]
    assert entry["action"] == "tenant.member.added"
    assert entry["actor_email"] == owner.email


def test_it_is_newest_first(api, owner):
    for email in ("first@example.edu", "second@example.edu"):
        api.post("/api/v1/members/", {"email": email, "role": Role.VIEWER}, format="json")

    results = api.get("/api/v1/audit/").json()["results"]

    assert results[0]["payload"]["email"] == "second@example.edu"


def test_it_can_be_filtered_by_action(api, owner):
    api.post(
        "/api/v1/members/",
        {"email": "filtered@example.edu", "role": Role.VIEWER},
        format="json",
    )
    api.post("/api/v1/api-keys/", {"name": "ci"}, format="json")

    body = api.get("/api/v1/audit/?action=tenant.api_key.issued").json()

    assert body["count"] == 1
    assert body["results"][0]["payload"]["name"] == "ci"


def test_the_action_list_comes_from_what_actually_happened(api, owner):
    api.post("/api/v1/api-keys/", {"name": "ci"}, format="json")

    actions = {
        row["action"]: row["count"]
        for row in api.get("/api/v1/audit/actions/").json()["actions"]
    }

    assert actions["tenant.api_key.issued"] == 1


def test_another_tenant_s_history_is_not_visible(api, owner, tenant):
    from gradellm.tenancy.models import Tenant
    from gradellm.tenancy.services import record_audit

    other = Tenant.objects.create(slug="rival-audit", name="Rival")
    record_audit(tenant=other, action="their.secret.action", payload={})

    actions = {row["action"] for row in api.get("/api/v1/audit/").json()["results"]}
    assert "their.secret.action" not in actions


def test_the_log_cannot_be_written_through_the_api(api, owner):
    assert api.post("/api/v1/audit/", {"action": "forged"}, format="json").status_code == 405


def test_reading_it_needs_more_than_read_access(api, tenant):
    api.force_authenticate(user=_member(tenant, Role.INSTRUCTOR, "nosy"))
    api.credentials(HTTP_X_TENANT=tenant.slug)

    assert api.get("/api/v1/audit/").status_code == 403


@pytest.mark.parametrize(
    ("role", "members", "connections", "rubrics", "submissions", "runs", "spend"),
    [
        (Role.OWNER, 200, 200, 200, 200, 200, 200),
        (Role.ADMIN, 200, 200, 200, 200, 200, 200),
        (Role.INSTRUCTOR, 403, 200, 200, 200, 200, 200),
        (Role.GRADER, 403, 403, 200, 200, 200, 403),
        (Role.VIEWER, 403, 403, 200, 200, 200, 403),
        (Role.STUDENT, 403, 403, 403, 200, 200, 403),
        (Role.SERVICE, 403, 403, 403, 200, 200, 403),
    ],
)
def test_organisation_role_matrix(
    api, tenant, role, members, connections, rubrics, submissions, runs, spend
):
    from rest_framework_simplejwt.tokens import RefreshToken

    from gradellm.tenancy.models import Tenant

    user = _member(tenant, role, "member")
    other = Tenant.objects.create(name="Second organisation", slug="second")
    Membership.objects.create(tenant=other, user=user, role=Role.OWNER)
    bearer = f"Bearer {RefreshToken.for_user(user).access_token}"
    for org in (tenant, other):
        api.credentials(HTTP_AUTHORIZATION=bearer, HTTP_X_TENANT=org.slug)
        assert api.get("/api/v1/me/").json()["active_tenant"] == org.slug
        permissions = {
            "members": members,
            "connections": connections,
            "rubrics": rubrics,
            "submissions": submissions,
            "runs": runs,
            "spend/summary": spend,
        }
        for resource, status in permissions.items():
            assert api.get(f"/api/v1/{resource}/").status_code == (
                status if org == tenant else 200
            ), resource


def test_students_can_submit_and_list_their_own_work(api, tenant, assignment, submission):
    user = _member(tenant, Role.STUDENT, "student")
    api.force_authenticate(user=user)
    response = api.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "files": [{"path": "design.md", "content": "Durable queue and idempotent results"}],
        },
        format="json",
    )
    assert response.status_code == 201, response.content
    created = response.json()["submission"]
    assert created["learner"]["email"] == user.email
    assert [row["id"] for row in api.get("/api/v1/submissions/").json()["results"]] == [
        created["id"]
    ]
    assert response.json()["evaluation"]["started"] is False


def test_suspended_organisation_is_absent_from_workspace_selection(api, tenant):
    from gradellm.tenancy.services import issue_api_key

    user = _member(tenant, Role.OWNER, "former-member")
    _, key = issue_api_key(tenant=tenant, name="ci", scopes=["run.read"])
    tenant.is_active = False
    tenant.save(update_fields=["is_active"])
    api.force_authenticate(user=user)
    assert api.get("/api/v1/me/").json()["tenants"] == []
    assert api.get("/api/v1/runs/").status_code == 403
    machine = APIClient()
    machine.credentials(HTTP_AUTHORIZATION=f"Bearer {key}")
    assert machine.get("/api/v1/me/").status_code == 401


@pytest.mark.parametrize("role", list(Role))
def test_rubric_writes_follow_the_published_role_permissions(api, tenant, role):
    from gradellm.rubrics.models import Rubric

    user = _member(tenant, role, "author")
    api.force_authenticate(user=user)
    response = api.post(
        "/api/v1/rubrics/", {"slug": "new-rubric", "title": "New rubric"}, format="json"
    )
    permitted = role in {Role.OWNER, Role.ADMIN, Role.INSTRUCTOR}
    assert response.status_code == (201 if permitted else 403)
    assert Rubric.objects.filter(tenant=tenant, slug="new-rubric").exists() == permitted


def test_student_run_list_follows_release_and_hold(api, tenant, rubric, submission):
    from django.utils import timezone

    from gradellm.evaluation.services import create_run
    from gradellm.scoring.models import Grade
    from gradellm.submissions.models import Learner

    user = _member(tenant, Role.STUDENT, "learner")
    submission.learner = Learner.objects.create(
        tenant=tenant, user=user, display_name="Learner"
    )
    submission.save(update_fields=["learner"])
    run = create_run(submission=submission, rubric=rubric)
    grade = Grade.objects.create(
        tenant=tenant, run=run, total_points=80, max_points=100, percentage=80
    )
    api.force_authenticate(user=user)
    assert api.get("/api/v1/runs/").json()["count"] == 0
    grade.released_at = timezone.now()
    grade.save(update_fields=["released_at"])
    assert [row["id"] for row in api.get("/api/v1/runs/").json()["results"]] == [str(run.pk)]
    assert api.get(f"/api/v1/runs/{run.pk}/").json()["grade"]["percentage"] == 80
    grade.released_at = None
    grade.save(update_fields=["released_at"])
    assert api.get(f"/api/v1/runs/{run.pk}/").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_concurrent_owner_role_changes_preserve_an_owner():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import close_old_connections, connection, connections

    from gradellm.tenancy.models import Tenant

    if not connection.features.has_select_for_update:
        pytest.skip("requires row-level locking")
    tenant = Tenant.objects.create(name="Office", slug="office")
    people = [_member(tenant, Role.OWNER, name) for name in ["alice", "bob"]]
    barrier = Barrier(2)

    def demote(user):
        close_old_connections()
        try:
            api = APIClient()
            api.force_authenticate(user=user)
            membership = Membership.objects.get(tenant=tenant, user=user)
            barrier.wait(timeout=5)
            return api.patch(
                f"/api/v1/members/{membership.pk}/", {"role": Role.ADMIN}, format="json"
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(demote, people)) == [200, 400]
    assert Membership.objects.filter(tenant=tenant, role=Role.OWNER).count() == 1


def test_only_permissions_held_by_the_actor_are_delegable(tenant):
    from types import SimpleNamespace

    from rest_framework.exceptions import PermissionDenied

    from gradellm.api.permissions import require_delegable

    actor = _member(tenant, Role.ADMIN, "department-admin")
    request = SimpleNamespace(
        user=actor, membership=Membership.objects.get(user=actor, tenant=tenant)
    )
    require_delegable(request, ["run.read", "submission.read_own", "integration.manage"])
    with pytest.raises(PermissionDenied):
        require_delegable(request, ["*"])


def test_assignment_and_share_editors_offer_only_local_relationships(
    tenant, rubric, assignment, submission
):
    from types import SimpleNamespace

    from gradellm.api.serializers import AssignmentSerializer, SubmissionSerializer
    from gradellm.boards.api import ParticipantLinkSerializer, ScoreboardSerializer
    from gradellm.submissions.models import Learner
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(name="Different organisation", slug="different")
    Learner.objects.create(tenant=other, display_name="Other course")
    local = Learner.objects.create(tenant=tenant, display_name="My course")
    context = {"request": SimpleNamespace(tenant=tenant)}
    assert local in ParticipantLinkSerializer(context=context).fields["learner"].queryset
    for serializer, field in [
        (AssignmentSerializer, "default_rubric"),
        (SubmissionSerializer, "assignment"),
        (ScoreboardSerializer, "assignments"),
        (ParticipantLinkSerializer, "learner"),
        (ParticipantLinkSerializer, "scoreboard"),
    ]:
        relation = serializer(context=context).fields[field]
        choices = getattr(relation, "child_relation", relation).queryset
        assert not choices.exclude(tenant=tenant).exists()


def test_student_upload_honors_attempt_limit_and_cooldown(api, tenant, assignment):
    from gradellm.configuration.services import set_assignment_override
    from gradellm.submissions.models import Submission

    user = _member(tenant, Role.STUDENT, "resubmitter")
    api.force_authenticate(user=user)
    body = {
        "assignment": assignment.slug,
        "files": [{"path": "design.md", "content": "Design memo"}],
        "auto_evaluate": False,
    }

    def upload():
        return api.post("/api/v1/submissions/", body, format="json")

    set_assignment_override(assignment, {"policy": {"resubmission": {"cooldown_minutes": 15}}})
    assert upload().status_code == 201
    response = upload()
    assert response.status_code == 429 and "15 minute(s) apart" in response.data["detail"]
    assert 0 < int(response["Retry-After"]) <= 900
    set_assignment_override(assignment, {"policy": {"resubmission": {"max_attempts": 2}}})
    second = upload()
    assert second.status_code == 201 and second.data["submission"]["attempt"] == 2
    response = upload()
    assert response.status_code == 409 and "allows 2 attempt(s)" in response.data["detail"]
    assert Submission.objects.filter(assignment=assignment, learner__user=user).count() == 2


@pytest.mark.django_db(transaction=True)
def test_simultaneous_student_uploads_observe_the_attempt_limit(tenant, assignment):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import close_old_connections, connection, connections

    from gradellm.configuration.services import set_assignment_override
    from gradellm.submissions.models import Submission

    if not connection.features.has_select_for_update:
        pytest.skip("requires row-level locking")
    user = _member(tenant, Role.STUDENT, "concurrent-learner")
    set_assignment_override(assignment, {"policy": {"resubmission": {"max_attempts": 2}}})
    barrier = Barrier(4)

    def upload(index):
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(user=user)
            barrier.wait(timeout=10)
            return client.post(
                "/api/v1/submissions/",
                {
                    "assignment": assignment.slug,
                    "files": [{"path": "design.md", "content": f"Draft {index}"}],
                    "auto_evaluate": False,
                },
                format="json",
                HTTP_X_TENANT=tenant.slug,
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sorted(pool.map(upload, range(4))) == [201, 201, 409, 409]
    attempts = Submission.objects.filter(assignment=assignment, learner__user=user).order_by(
        "attempt"
    )
    assert list(attempts.values_list("attempt", flat=True)) == [1, 2]


def test_student_can_upload_binary_files_with_inline_notes(api, tenant, assignment):
    from django.core.files.uploadedfile import SimpleUploadedFile

    user = _member(tenant, Role.STUDENT, "mixed-upload")
    api.force_authenticate(user=user)

    def upload(inline):
        return api.post(
            "/api/v1/submissions/",
            {
                "assignment": assignment.slug,
                "auto_evaluate": "false",
                "files": SimpleUploadedFile(
                    "render.png", b"\x89PNG\r\n\x1a\n", content_type="image/png"
                ),
                "inline_files": inline,
            },
            format="multipart",
        )

    assert upload("invalid").status_code == 400
    response = upload('[{"path":"notes/design.md","content":"Preserve the first delivery."}]')
    assert response.status_code == 201
    submission = response.data["submission"]
    assert submission["attempt"] == 1 and submission["asset_count"] == 2
    assert {row["path"] for row in submission["assets"]} == {"render.png", "notes/design.md"}
