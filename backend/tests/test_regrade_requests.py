from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.boards.models import ParticipantLink, RegradeRequest
from gradellm.evaluation.models import EvaluationRun
from gradellm.scoring.models import Grade
from gradellm.submissions.models import Learner, Submission
from gradellm.tenancy.models import Membership, Role, Tenant

REASON = "The boundary case passes when I run it on Python 3.12."


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()


@pytest.fixture
def graded(tenant, assignment, rubric):
    def make(name="Ada", released=True):
        learner = Learner.objects.create(tenant=tenant, display_name=name)
        submission = Submission.objects.create(
            tenant=tenant, assignment=assignment, learner=learner
        )
        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        Grade.objects.create(
            tenant=tenant,
            run=run,
            total_points=50,
            max_points=100,
            percentage=50,
            released_at=timezone.now() if released else None,
        )
        return ParticipantLink.objects.create(tenant=tenant, learner=learner), run

    return make


def ask(token, run_id, **extra):
    return APIClient().post(
        f"/api/v1/participants/{token}/regrades/",
        {"run_id": str(run_id), "reason": REASON, **extra},
        format="json",
    )


def staff(tenant, role):
    user = get_user_model().objects.create_user(username=f"{role}-{tenant.slug}")
    Membership.objects.create(tenant=tenant, user=user, role=role)
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def test_a_learner_can_ask_once_and_see_the_request(graded):
    link, run = graded()

    assert ask(link.token, run.pk).status_code == 201
    assert ask(link.token, run.pk).status_code == 409
    rows = APIClient().get(f"/api/v1/participants/{link.token}/regrades/").json()
    assert [(row["run_id"], row["status"]) for row in rows] == [(str(run.pk), "pending")]


def test_an_unknown_token_is_refused(graded):
    _, run = graded()

    assert ask("made-up", run.pk).status_code == 404
    assert APIClient().get("/api/v1/participants/made-up/regrades/").status_code == 404
    assert not RegradeRequest.objects.exists()


@pytest.mark.parametrize("field", ["revoked_at", "expires_at"])
def test_a_revoked_or_expired_token_is_refused(graded, field):
    link, run = graded()
    setattr(link, field, timezone.now())
    link.save()

    assert ask(link.token, run.pk).status_code == 404
    assert not RegradeRequest.objects.exists()


def test_a_learner_cannot_question_someone_elses_or_an_unreleased_grade(graded):
    link, _ = graded()
    _, other = graded("Grace")
    hidden_link, hidden = graded("Alan", released=False)

    assert ask(link.token, other.pk).status_code == 404
    assert ask(hidden_link.token, hidden.pk).status_code == 404
    assert not RegradeRequest.objects.exists()


def test_the_reason_and_criterion_are_checked(graded):
    link, run = graded()

    assert ask(link.token, run.pk, reason="too short").status_code == 400
    assert ask(link.token, run.pk, criterion_key="missing").status_code == 400
    key = run.rubric.criteria.first().key
    assert ask(link.token, run.pk, criterion_key=key).status_code == 201


def test_each_link_has_its_own_rate_limit(graded):
    link, run = graded()
    other_link, other_run = graded("Grace")

    codes = [ask(link.token, run.pk).status_code for _ in range(6)]

    assert codes[-1] == 429
    assert ask(other_link.token, other_run.pk).status_code == 201


def test_staff_see_and_close_only_their_workspace(graded, tenant):
    link, run = graded()
    request_id = ask(link.token, run.pk).json()["id"]
    stranger = staff(Tenant.objects.create(slug="other", name="Other"), Role.OWNER)
    grader, viewer = staff(tenant, Role.GRADER), staff(tenant, Role.VIEWER)
    url = f"/api/v1/regrades/{request_id}/resolve/"
    body = {"status": "approved", "resolution_note": "Two points restored."}

    assert stranger.get("/api/v1/regrades/").json()["results"] == []
    assert stranger.post(url, body, format="json").status_code == 404
    assert viewer.post(url, body, format="json").status_code == 403
    assert APIClient().get("/api/v1/regrades/").status_code == 401

    row = grader.get("/api/v1/regrades/?status=pending").json()["results"][0]
    assert (row["learner_name"], row["status"]) == ("Ada", "pending")
    assert grader.post(url, body, format="json").json()["status"] == "approved"
    assert grader.post(url, body, format="json").status_code == 409


def test_the_feature_can_be_turned_off(graded, settings):
    link, run = graded()
    settings.GRADELLM = {**settings.GRADELLM, "REGRADE_REQUESTS": False}

    assert ask(link.token, run.pk).status_code == 503
