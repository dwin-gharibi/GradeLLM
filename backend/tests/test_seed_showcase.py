from __future__ import annotations

import pytest
from django.core.management import CommandError, call_command

from gradellm.boards.models import RegradeRequest, Scoreboard
from gradellm.boards.services import standings
from gradellm.core.showcase import BRIEFS, LEARNERS, REGRADES
from gradellm.evaluation.models import EvaluationRun
from gradellm.submissions.models import Learner, Submission
from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def passwords(monkeypatch):
    monkeypatch.setenv("SHOWCASE_ADMIN_PASSWORD", "Quiet-Saffron-Harbour-91")
    monkeypatch.setenv("SHOWCASE_MEMBER_PASSWORD", "Copper-Lantern-Meadow-47")


def seed(**options):
    call_command(
        "seed_showcase", **{"judges": "heuristic", "pause": 0, "min_verdicts": 1, **options}
    )


def test_the_showcase_refuses_a_weak_password(monkeypatch):
    monkeypatch.setenv("SHOWCASE_ADMIN_PASSWORD", "demo-password")
    with pytest.raises(CommandError, match="SHOWCASE_ADMIN_PASSWORD"):
        seed(no_evaluate=True)
    assert not Membership.objects.exists()


def test_the_showcase_is_complete_and_safe_to_repeat(passwords):
    seed()
    seed()

    works = sum(len(brief.works) for brief in BRIEFS)
    assert Learner.objects.count() == len(LEARNERS)
    assert Submission.objects.count() == EvaluationRun.objects.count() == works
    assert Membership.objects.get(role=Role.OWNER).user.check_password(
        "Quiet-Saffron-Harbour-91"
    )
    assert Scoreboard.objects.count() == 2
    assert all(standings(board).entrants for board in Scoreboard.objects.all())
    assert RegradeRequest.objects.count() == len(REGRADES)
    assert not RegradeRequest.objects.filter(run__grade__released_at=None).exists()
