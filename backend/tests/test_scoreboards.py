from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.boards import services
from gradellm.boards.models import Naming, ParticipantLink, Ranking, Scoreboard, Visibility
from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.feedback.models import FeedbackItem, FeedbackReport
from gradellm.scoring.models import CriterionScore, Grade
from gradellm.submissions.models import Learner
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


def _user(tenant, role=Role.INSTRUCTOR, username="organiser"):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


def _entrant(
    tenant,
    assignment,
    rubric,
    name,
    points,
    *,
    released=True,
    when=None,
    status=RunStatus.COMPLETED,
):
    learner = Learner.objects.filter(tenant=tenant, display_name=name).first()
    if learner is None:
        learner = Learner.objects.create(tenant=tenant, display_name=name)
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        files=[IncomingFile(path="main.py", data=f"# {name} {points}\n".encode())],
    )
    run = EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=status
    )
    if when is not None:
        EvaluationRun.objects.filter(pk=run.pk).update(created_at=when)
        run.refresh_from_db()
    Grade.objects.create(
        tenant=tenant,
        run=run,
        total_points=points,
        max_points=100.0,
        percentage=points,
        letter="A" if points >= 90 else "B",
        passed=points >= 60,
        confidence=0.9,
        released_at=timezone.now() if released else None,
    )
    return learner, run


@pytest.fixture
def board(tenant, assignment):
    board = Scoreboard.objects.create(
        tenant=tenant,
        slug="finals",
        title="Finals",
        description="The last round.",
        visibility=Visibility.LINK,
    )
    board.assignments.add(assignment)
    return board


class TestTheOrderOfTheTable:
    def test_entrants_are_ranked_by_points(self, tenant, assignment, rubric, board):
        _entrant(tenant, assignment, rubric, "Ada", 91.0)
        _entrant(tenant, assignment, rubric, "Grace", 74.0)
        _entrant(tenant, assignment, rubric, "Alan", 88.0)

        rows = services.compute(board).rows

        assert [row.label for row in rows] == ["Ada", "Alan", "Grace"]
        assert [row.position for row in rows] == [1, 2, 3]

    def test_the_earlier_of_two_equal_scores_ranks_first(
        self, tenant, assignment, rubric, board
    ):
        earlier = timezone.now() - timedelta(hours=2)
        _entrant(tenant, assignment, rubric, "First", 80.0, when=earlier)
        _entrant(tenant, assignment, rubric, "Second", 80.0)

        rows = services.compute(board).rows

        assert [row.label for row in rows] == ["First", "Second"], (
            "a contest that breaks ties at random cannot be argued with; "
            "whoever got there first ranks first"
        )

    def test_only_the_best_attempt_counts_by_default(self, tenant, assignment, rubric, board):
        _entrant(tenant, assignment, rubric, "Ada", 50.0)
        _entrant(tenant, assignment, rubric, "Ada", 92.0)

        rows = services.compute(board).rows

        assert len(rows) == 1
        assert rows[0].points == 92.0
        assert rows[0].attempts == 2

    def test_a_board_can_count_the_latest_attempt_instead(
        self, tenant, assignment, rubric, board
    ):
        board.ranking = Ranking.LATEST
        board.save()
        _entrant(
            tenant, assignment, rubric, "Ada", 92.0, when=timezone.now() - timedelta(hours=1)
        )
        _entrant(tenant, assignment, rubric, "Ada", 50.0)

        rows = services.compute(board).rows

        assert rows[0].points == 50.0


class TestWhoIsShown:
    def test_names_can_be_replaced_with_a_position(self, tenant, assignment, rubric, board):
        board.naming = Naming.ANONYMOUS
        board.save()
        _entrant(tenant, assignment, rubric, "Ada", 91.0)

        rows = services.compute(board).rows

        assert rows[0].label == "Entrant 1"
        assert "Ada" not in rows[0].label

    def test_a_handle_is_used_when_the_entrant_chose_one(
        self, tenant, assignment, rubric, board
    ):
        board.naming = Naming.HANDLE
        board.save()
        learner, _ = _entrant(tenant, assignment, rubric, "Ada", 91.0)
        ParticipantLink.objects.create(
            tenant=tenant, learner=learner, scoreboard=board, handle="countess"
        )

        assert services.compute(board).rows[0].label == "countess"

    def test_an_entrant_without_a_handle_gets_a_stable_pseudonym(
        self, tenant, assignment, rubric, board
    ):
        board.naming = Naming.HANDLE
        board.save()
        _entrant(tenant, assignment, rubric, "Ada", 91.0)

        first = services.compute(board).rows[0].label
        second = services.compute(board).rows[0].label

        assert first == second
        assert "Ada" not in first


class TestWhatIsKeptOff:
    def test_an_unreleased_grade_does_not_appear(self, tenant, assignment, rubric, board):
        _entrant(tenant, assignment, rubric, "Ada", 91.0, released=False)

        assert services.compute(board).rows == []

    def test_a_run_held_for_review_does_not_appear(self, tenant, assignment, rubric, board):
        _entrant(tenant, assignment, rubric, "Ada", 91.0, status=RunStatus.NEEDS_REVIEW)

        assert services.compute(board).rows == []

    def test_an_open_red_flag_keeps_an_entrant_off_the_table(
        self, tenant, assignment, rubric, board
    ):
        from gradellm.core.enums import EvidenceKind, Severity
        from gradellm.evidence.models import Evidence
        from gradellm.integrity.services import raise_flags

        _, run = _entrant(tenant, assignment, rubric, "Ada", 91.0)
        Evidence.objects.create(
            tenant=tenant,
            run=run,
            key="integrity.ai_authored",
            kind=EvidenceKind.VIOLATION,
            modality="static",
            severity=Severity.HIGH,
            summary="Authorship signals are present.",
            producer="integrity.authorship",
            artifacts={"score": 0.9},
        )
        raise_flags(run)

        assert services.compute(board).rows == [], (
            "publishing a leaderboard position for work that is under review "
            "makes a public claim the workspace has not stood behind yet"
        )

    def test_a_board_can_be_told_to_show_held_work_anyway(
        self, tenant, assignment, rubric, board
    ):
        board.include_held = True
        board.save()
        _entrant(tenant, assignment, rubric, "Ada", 91.0, status=RunStatus.NEEDS_REVIEW)

        assert len(services.compute(board).rows) == 1

    def test_another_tenants_grades_never_appear(self, tenant, assignment, rubric, board):
        from gradellm.tenancy.models import Tenant

        other = Tenant.objects.create(slug="rival", name="Rival")
        Scoreboard.objects.create(tenant=other, slug="finals", title="Finals")
        _entrant(tenant, assignment, rubric, "Ada", 91.0)

        rows = services.compute(Scoreboard.objects.get(tenant=other)).rows

        assert rows == []


class TestFreezing:
    def test_a_frozen_board_stops_at_the_freeze(self, tenant, assignment, rubric, board):
        old = timezone.now() - timedelta(hours=3)
        _entrant(tenant, assignment, rubric, "Early", 60.0, when=old)
        board.frozen_at = timezone.now() - timedelta(hours=1)
        board.save()
        _entrant(tenant, assignment, rubric, "Late", 99.0)

        table = services.compute(board)

        assert table.frozen is True
        assert [row.label for row in table.rows] == ["Early"], (
            "a contest freeze exists so the last hour is played blind; a board "
            "that keeps updating through it defeats the point"
        )

    def test_an_unfrozen_board_shows_everything(self, tenant, assignment, rubric, board):
        _entrant(tenant, assignment, rubric, "Early", 60.0)
        _entrant(tenant, assignment, rubric, "Late", 99.0)

        assert len(services.compute(board).rows) == 2


class TestSharingByLink:
    def test_a_shared_board_is_readable_without_signing_in(
        self, tenant, assignment, rubric, board
    ):
        _entrant(tenant, assignment, rubric, "Ada", 91.0)

        response = APIClient().get(f"/api/v1/boards/{board.share_token}/")

        assert response.status_code == 200
        body = response.json()
        assert body["board"]["title"] == "Finals"
        assert body["rows"][0]["label"] == "Ada"

    def test_the_response_carries_no_learner_identifiers(
        self, tenant, assignment, rubric, board
    ):
        learner, run = _entrant(tenant, assignment, rubric, "Ada", 91.0)

        body = APIClient().get(f"/api/v1/boards/{board.share_token}/").json()

        blob = str(body)
        assert str(learner.id) not in blob, (
            "a public table that leaks internal ids hands anyone a key to the "
            "rest of the API surface"
        )
        assert str(run.id) not in blob

    def test_a_private_board_is_not_readable_by_link(self, tenant, board):
        board.visibility = Visibility.PRIVATE
        board.save()

        assert APIClient().get(f"/api/v1/boards/{board.share_token}/").status_code == 404

    def test_a_participants_only_board_refuses_the_public_link(self, tenant, board):
        board.visibility = Visibility.PARTICIPANTS
        board.save()

        assert APIClient().get(f"/api/v1/boards/{board.share_token}/").status_code == 403

    def test_a_board_that_has_not_opened_says_so(self, tenant, board):
        board.opens_at = timezone.now() + timedelta(days=1)
        board.save()

        response = APIClient().get(f"/api/v1/boards/{board.share_token}/")

        assert response.status_code == 409
        assert response.json()["opens_at"]

    def test_an_unknown_token_is_a_plain_404(self):
        response = APIClient().get("/api/v1/boards/not-a-real-token/")

        assert response.status_code == 404

    def test_rotating_the_token_breaks_the_old_link(self, tenant, board):
        client = APIClient()
        client.force_authenticate(user=_user(tenant))
        client.credentials(HTTP_X_TENANT=tenant.slug)
        old = board.share_token

        response = client.post(f"/api/v1/scoreboards/{board.id}/rotate/")

        assert response.status_code == 200
        assert response.json()["share_token"] != old
        assert APIClient().get(f"/api/v1/boards/{old}/").status_code == 404


class TestAParticipantsOwnPage:
    @pytest.fixture
    def link(self, tenant, assignment, rubric, board):
        learner, _ = _entrant(tenant, assignment, rubric, "Ada", 91.0)
        _entrant(tenant, assignment, rubric, "Grace", 74.0)
        return ParticipantLink.objects.create(tenant=tenant, learner=learner, scoreboard=board)

    def test_it_shows_their_own_attempts(self, link):
        body = APIClient().get(f"/api/v1/participants/{link.token}/").json()

        assert body["you"]["name"] == "Ada"
        assert len(body["attempts"]) == 1
        assert body["attempts"][0]["points"] == 91.0

    def test_private_rankings_do_not_cancel_personal_dashboard_access(self, link, board):
        client = APIClient()
        url = f"/api/v1/participants/{link.token}/"
        board.visibility = Visibility.PARTICIPANTS
        board.save()
        assert client.get(url + "standings/").status_code == 200
        assert client.get(url).json()["standing"]["position"] == 1
        assert client.get(f"/api/v1/boards/{board.share_token}/").status_code == 403

        board.visibility = Visibility.PRIVATE
        board.save()
        result = client.get(url)
        assert result.json()["standing"] is None
        assert result.json()["attempts"][0]["points"] == 91
        assert "no-store" in result["Cache-Control"]
        assert client.get(url + "standings/").status_code == 404

    def test_internal_preview_cannot_populate_shared_rankings_with_unreleased_work(
        self, link, board, tenant, assignment, rubric
    ):
        client = APIClient()
        board.released_only = False
        board.save()
        _entrant(tenant, assignment, rubric, "Draft", 99, released=False)
        assert services.standings(board).entrants == 3
        public = f"/api/v1/boards/{board.share_token}/"
        personal = f"/api/v1/participants/{link.token}/"
        for path in (public, personal + "standings/"):
            response = client.get(path)
            assert response.json()["entrants"] == 2
            assert "no-store" in response["Cache-Control"]
        assert client.get(personal).json()["standing"]["entrants"] == 2

        Grade.objects.filter(run__submission__learner=link.learner).update(released_at=None)
        assert client.get(public).json()["entrants"] == 1
        assert client.get(personal + "standings/").json()["entrants"] == 1

    def test_roster_readers_cannot_list_personal_bearer_tokens(self, tenant, link):
        client = APIClient()
        client.credentials(HTTP_X_TENANT=tenant.slug)
        client.force_authenticate(user=_user(tenant, Role.VIEWER, "reader"))
        url = "/api/v1/participant-links/"
        assert client.get(url).status_code == 403
        assert client.get(f"{url}{link.pk}/").status_code == 403
        client.force_authenticate(user=_user(tenant, Role.INSTRUCTOR, "teacher"))
        assert client.get(f"{url}{link.pk}/").json()["token"] == link.token

    def test_only_published_feedback_and_skill_scores_reach_the_participant(
        self, link, tenant, assignment, rubric
    ):
        run = EvaluationRun.objects.get(submission__learner=link.learner)
        criterion = rubric.criteria.get(key="correctness")
        report = FeedbackReport.objects.create(tenant=tenant, run=run, summary="Reviewed")
        FeedbackItem.objects.create(
            tenant=tenant,
            run=run,
            criterion=criterion,
            body="All tests passed",
            sentiment="strength",
        )
        CriterionScore.objects.create(tenant=tenant, run=run, criterion=criterion, ratio=0.9)
        _, held = _entrant(tenant, assignment, rubric, "Ada", 30, released=False)
        CriterionScore.objects.create(tenant=tenant, run=held, criterion=criterion, ratio=0.3)
        url = f"/api/v1/participants/{link.token}/"
        dashboard = APIClient().get(url).json()
        assert dashboard["attempts"][0]["feedback"] == []
        assert dashboard["attempts"][0]["summary"] == ""
        assert dashboard["pending"] == 1
        assert dashboard["skills"][0]["samples"] == 1
        assert dashboard["skills"][0]["mean"] == 0.9

        report.released_at = timezone.now()
        report.save(update_fields=["released_at"])
        attempt = APIClient().get(url).json()["attempts"][0]
        assert attempt["summary"] == "Reviewed"
        assert attempt["feedback"] == [
            {
                "criterion": "correctness",
                "title": criterion.title,
                "body": "All tests passed",
                "kind": "strength",
            }
        ]

    def test_it_shows_where_they_stand(self, link):
        body = APIClient().get(f"/api/v1/participants/{link.token}/").json()

        assert body["standing"]["position"] == 1
        assert body["standing"]["entrants"] == 2

    def test_it_does_not_carry_anyone_elses_work(self, link, tenant, assignment, rubric):
        body = APIClient().get(f"/api/v1/participants/{link.token}/").json()

        assert all(attempt["assignment"] for attempt in body["attempts"])
        assert "Grace" not in str(body["attempts"])

    def test_a_revoked_link_stops_working(self, link):
        link.revoked_at = timezone.now()
        link.save()

        assert APIClient().get(f"/api/v1/participants/{link.token}/").status_code == 404

    def test_an_expired_link_stops_working(self, link):
        link.expires_at = timezone.now() - timedelta(minutes=1)
        link.save()

        assert APIClient().get(f"/api/v1/participants/{link.token}/").status_code == 404

    def test_an_unheld_grade_is_not_shown_before_release(
        self, tenant, assignment, rubric, board
    ):
        learner, _ = _entrant(tenant, assignment, rubric, "Held", 91.0, released=False)
        link = ParticipantLink.objects.create(tenant=tenant, learner=learner, scoreboard=board)

        body = APIClient().get(f"/api/v1/participants/{link.token}/").json()

        assert body["attempts"] == []
        assert body["pending"] == 1, (
            "telling someone a grade exists but is not ready is kinder than "
            "showing them nothing at all"
        )

    def test_the_standings_it_serves_mark_which_row_is_theirs(self, link):
        body = APIClient().get(f"/api/v1/participants/{link.token}/standings/").json()

        mine = [row for row in body["rows"] if row["is_you"]]
        assert len(mine) == 1
        assert mine[0]["label"] == "Ada"

    def test_the_nearby_rows_mark_which_one_is_theirs(self, link):
        body = APIClient().get(f"/api/v1/participants/{link.token}/").json()

        mine = [row for row in body["standing"]["nearby"] if row["is_you"]]
        assert len(mine) == 1, (
            "a table of neighbours that does not say which row is yours is "
            "harder to read than no table"
        )
        assert mine[0]["label"] == "Ada"

    def test_no_other_entrants_identifiers_reach_the_page(self, link, tenant):
        import json
        import re

        raw = APIClient().get(f"/api/v1/participants/{link.token}/").json()
        found = set(
            re.findall(
                r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                json.dumps(raw),
            )
        )
        own = {attempt["run_id"] for attempt in raw["attempts"]}
        assert found <= own, (
            "the only identifiers on someone's own page should be their own; "
            f"these belong to someone else: {sorted(found - own)}"
        )

    def test_a_view_is_counted(self, link):
        APIClient().get(f"/api/v1/participants/{link.token}/")
        link.refresh_from_db()

        assert link.views == 1
        assert link.last_seen_at is not None


class TestManagingBoards:
    def test_a_service_account_can_create_a_board_without_a_user_fk(self, tenant):
        from gradellm.tenancy.services import issue_api_key

        client = APIClient()
        _, key = issue_api_key(
            tenant=tenant, name="board writer", scopes=["rubric.write", "run.read"]
        )
        response = client.post(
            "/api/v1/scoreboards/",
            {"slug": "service-board", "title": "Service board"},
            format="json",
            HTTP_AUTHORIZATION="Bearer " + key,
        )
        assert response.status_code == 201, response.content
        assert (
            Scoreboard.objects.get(tenant=tenant, pk=response.json()["id"]).created_by is None
        )

    @pytest.fixture
    def api(self, tenant):
        client = APIClient()
        client.force_authenticate(user=_user(tenant))
        client.credentials(HTTP_X_TENANT=tenant.slug)
        return client

    def test_a_board_can_be_created(self, api, assignment):
        response = api.post(
            "/api/v1/scoreboards/",
            {
                "slug": "round-one",
                "title": "Round one",
                "assignments": [str(assignment.id)],
                "visibility": "link",
            },
            format="json",
        )

        assert response.status_code == 201
        assert response.json()["share_url"].startswith("/board/")

    def test_a_private_board_offers_no_share_url(self, api):
        response = api.post(
            "/api/v1/scoreboards/",
            {"slug": "internal", "title": "Internal", "visibility": "private"},
            format="json",
        )

        assert response.json()["share_url"] == ""

    def test_a_refresh_faster_than_five_seconds_is_refused(self, api):
        response = api.post(
            "/api/v1/scoreboards/",
            {"slug": "fast", "title": "Fast", "refresh_seconds": 1},
            format="json",
        )

        assert response.status_code == 400
        assert "refresh_seconds" in response.json()

    def test_a_board_cannot_close_before_it_opens(self, api):
        now = timezone.now()
        response = api.post(
            "/api/v1/scoreboards/",
            {
                "slug": "backwards",
                "title": "Backwards",
                "opens_at": (now + timedelta(hours=2)).isoformat(),
                "closes_at": (now + timedelta(hours=1)).isoformat(),
            },
            format="json",
        )

        assert response.status_code == 400

    def test_two_boards_in_one_workspace_cannot_share_a_slug(self, api, board):
        response = api.post(
            "/api/v1/scoreboards/",
            {"slug": "finals", "title": "Finals again"},
            format="json",
        )

        assert response.status_code == 400

    def test_a_viewer_cannot_create_one(self, tenant):
        client = APIClient()
        client.force_authenticate(user=_user(tenant, role=Role.VIEWER, username="viewer"))
        client.credentials(HTTP_X_TENANT=tenant.slug)

        response = client.post(
            "/api/v1/scoreboards/", {"slug": "nope", "title": "Nope"}, format="json"
        )

        assert response.status_code == 403

    def test_creating_one_is_written_to_the_audit_log(self, api, tenant):
        from gradellm.tenancy.models import AuditLog

        api.post("/api/v1/scoreboards/", {"slug": "logged", "title": "Logged"}, format="json")

        assert AuditLog.objects.filter(tenant=tenant, action="scoreboard.created").exists()
