import os
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from rest_framework_simplejwt.tokens import AccessToken

from gradellm.actions.review import hold, release
from gradellm.boards.models import ParticipantLink, Scoreboard, Visibility
from gradellm.integrations.models import Connection
from gradellm.scoring.models import Grade
from gradellm.submissions.models import Assignment
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key


@transaction.atomic
def browser_fixtures():
    tenant = Tenant.objects.get(slug="demo")
    assignment = Assignment.objects.get(tenant=tenant, slug="lru-cache")
    grades = Grade.objects.filter(
        tenant=tenant,
        run__submission__assignment=assignment,
        run__submission__learner__isnull=False,
    ).select_related("run__submission__learner")
    grade = grades.order_by("-percentage", "pk").first()
    if grade is None:
        raise RuntimeError("The seeded cohort produced no learner grade")
    held = grades.exclude(pk=grade.pk).order_by("percentage", "pk").first()
    if held is None:
        raise RuntimeError("The browser review queue needs a second learner grade")
    if not held.needs_human_review or held.is_released:
        if not held.is_released:
            release(run=held.run, actor=None, reason="Prepare a published grade for review")
        hold(run=held.run, actor=None, reason="Recheck the submission before publication")

    users = get_user_model().objects
    password = secrets.token_urlsafe(32)
    instructor = users.create_user(username="browser-instructor", password=password)
    for slug, role in (
        ("browser-owner", Role.OWNER),
        ("browser-reader", Role.INSTRUCTOR),
    ):
        org = Tenant.objects.create(slug=slug, name=slug)
        Membership.objects.create(user=instructor, tenant=org, role=role)
        Connection.objects.create(
            tenant=org,
            connector="webhook",
            label=f"Course connection for {slug}",
            is_active=False,
        )

    learner = users.create_user(
        username="browser-learner", email="learner@example.invalid"
    )
    Membership.objects.create(user=learner, tenant=tenant, role=Role.STUDENT)
    token = AccessToken.for_user(learner)
    token.set_exp(lifetime=timedelta(hours=1))
    _, key = issue_api_key(tenant=tenant, name="browser-tests", scopes=["*"])

    if not grade.is_released:
        release(
            run=grade.run,
            actor=None,
            reason="Publish the reviewed browser-test fixture",
        )
    board = Scoreboard.objects.create(
        tenant=tenant,
        slug="browser-board",
        title="Browser test results",
        visibility=Visibility.LINK,
        include_held=True,
        hide_flagged=False,
    )
    board.assignments.add(assignment)
    link = ParticipantLink.objects.create(
        tenant=tenant, learner=grade.run.submission.learner, scoreboard=board
    )
    return {
        "KEY": key,
        "TENANT": tenant.slug,
        "ASSIGNMENT": assignment.title,
        "GRADED_RUN": str(grade.run_id),
        "STUDENT_TOKEN": str(token),
        "BOARD_TOKEN": board.share_token,
        "PARTICIPANT_TOKEN": link.token,
        "ORG_USER": instructor.username,
        "ORG_PASSWORD": password,
        "OWNER_ORG": "browser-owner",
        "READER_ORG": "browser-reader",
    }


with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env_file:
    for name, value in browser_fixtures().items():
        if name == "KEY" or name.endswith(("TOKEN", "PASSWORD")):
            print(f"::add-mask::{value}")
        env_file.write(f"GRADELLM_E2E_{name}={value}\n")
