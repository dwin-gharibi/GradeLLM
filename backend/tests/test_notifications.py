from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.notifications import emitters, events, services
from gradellm.notifications.models import Notification, NotificationPreference
from gradellm.notifications.tasks import prune_notifications, push_notification
from gradellm.submissions.models import Assignment, Learner
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.tenancy.models import Membership, Role, Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="marker", password="test-password")


@pytest.fixture
def other_user(db):
    return get_user_model().objects.create_user(username="rival", password="test-password")


@pytest.fixture
def client(user, tenant):
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def other_tenant(db):
    return Tenant.objects.create(slug="rival-uni", name="Rival University")


def headers(tenant) -> dict:
    return {"HTTP_X_TENANT": tenant.slug}


def force_review(rubric):
    rubric.review_confidence_threshold = 1.0
    rubric.save(update_fields=["review_confidence_threshold"])
    return rubric


class TestPipelineEmission:
    def test_a_run_that_needs_review_produces_one_routable_notification(
        self, submission, rubric, tenant, user
    ):
        force_review(rubric)
        run = run_evaluation(
            create_run(submission=submission, rubric=rubric, triggered_by=user)
        )
        assert run.status == RunStatus.NEEDS_REVIEW

        rows = list(Notification.objects.filter(tenant=tenant))
        assert len(rows) == 1, [(r.event_type, r.title) for r in rows]

        notification = rows[0]
        assert notification.event_type == events.RUN_NEEDS_REVIEW
        assert notification.severity == events.NotificationSeverity.WARNING
        assert notification.recipient == user
        assert notification.count == 1

        assert notification.target_id == str(run.id)
        assert notification.target_type.model == "evaluationrun"
        assert notification.target == run
        assert notification.target_path == f"/review?run={run.id}"
        assert notification.payload["run_id"] == str(run.id)

    def test_a_completed_run_notifies_and_names_the_run(self, submission, rubric, tenant, user):
        run = run_evaluation(
            create_run(submission=submission, rubric=rubric, triggered_by=user)
        )
        assert run.status == RunStatus.COMPLETED

        notification = Notification.objects.get(tenant=tenant)
        assert notification.event_type == events.RUN_COMPLETED
        assert notification.target_path == f"/runs/{run.id}"

    def test_a_run_with_no_trigger_goes_to_the_whole_tenant(self, submission, rubric, tenant):
        run_evaluation(create_run(submission=submission, rubric=rubric))

        notification = Notification.objects.get(tenant=tenant)
        assert notification.recipient_id is None

    def test_an_orchestration_failure_is_reported(self, submission, rubric, tenant, user):
        rubric.grade_bands = [["A"], ["F"]]
        rubric.save(update_fields=["grade_bands"])

        run = create_run(submission=submission, rubric=rubric, triggered_by=user)
        with pytest.raises(ValueError):
            run_evaluation(run)

        run.refresh_from_db()
        assert run.status == RunStatus.FAILED

        notification = Notification.objects.get(tenant=tenant)
        assert notification.event_type == events.RUN_FAILED
        assert notification.severity == events.NotificationSeverity.ERROR
        assert notification.payload["assignment_id"] == str(submission.assignment_id)

    def test_a_degraded_judge_panel_is_reported(self, submission, rubric, tenant):
        run_evaluation(
            create_run(
                submission=submission,
                rubric=rubric,
                options={"worker_config": {"judge.panel": {"judges": ["ghost"]}}},
            )
        )

        notification = Notification.objects.get(
            tenant=tenant, event_type=events.JUDGE_UNAVAILABLE
        )
        assert notification.payload["unavailable"] == ["ghost"]
        assert notification.count == rubric.criteria.count()


class TestDeduplication:
    def _failed_cohort(self, tenant, assignment, rubric, size: int) -> list[EvaluationRun]:
        runs = []
        for index in range(size):
            learner = Learner.objects.create(
                tenant=tenant, display_name=f"Student {index}", email=f"s{index}@example.edu"
            )
            submission = ingest_submission(
                tenant=tenant,
                assignment=assignment,
                learner=learner,
                files=[IncomingFile(path="main.py", data=b"x = 1\n")],
            )
            runs.append(
                EvaluationRun.objects.create(
                    tenant=tenant,
                    submission=submission,
                    rubric=rubric,
                    status=RunStatus.FAILED,
                    error="RuntimeError: the sandbox image is broken",
                )
            )
        return runs

    def test_forty_failures_in_one_cohort_are_one_row(self, tenant, assignment, rubric):
        for run in self._failed_cohort(tenant, assignment, rubric, 40):
            emitters.run_finished(run)

        rows = list(Notification.objects.filter(tenant=tenant))
        assert len(rows) == 1
        assert rows[0].count == 40
        assert rows[0].event_type == events.RUN_FAILED
        assert rows[0].target_path == f"/runs?assignment={assignment.id}&status=failed"

    def test_created_at_pins_the_first_and_last_occurred_at_the_latest(
        self, tenant, assignment, rubric
    ):
        runs = self._failed_cohort(tenant, assignment, rubric, 2)
        emitters.run_finished(runs[0])
        first = Notification.objects.get(tenant=tenant)

        emitters.run_finished(runs[1])
        first.refresh_from_db()
        assert first.created_at < first.last_occurred_at

    def test_a_read_group_starts_a_fresh_row_when_it_happens_again(
        self, tenant, assignment, rubric, user
    ):
        runs = self._failed_cohort(tenant, assignment, rubric, 2)
        emitters.run_finished(runs[0])
        assert services.mark_all_read(tenant, user) == 1

        emitters.run_finished(runs[1])
        assert Notification.objects.filter(tenant=tenant).count() == 2
        assert Notification.objects.filter(tenant=tenant, read_at__isnull=True).count() == 1

    def test_different_assignments_do_not_fold_together(self, tenant, assignment, rubric):
        other = Assignment.objects.create(
            tenant=tenant,
            slug="essay",
            title="Reflective essay",
            instructions="Write about it.",
            default_rubric=rubric,
        )
        emitters.run_finished(self._failed_cohort(tenant, assignment, rubric, 1)[0])
        emitters.run_finished(self._failed_cohort(tenant, other, rubric, 1)[0])

        assert Notification.objects.filter(tenant=tenant).count() == 2

    def test_two_tenants_never_share_a_group(self, tenant, assignment, rubric, other_tenant):
        emitters.run_finished(self._failed_cohort(tenant, assignment, rubric, 1)[0])

        other_rubric = rubric
        other_rubric.pk = None
        other_rubric.id = None
        other_rubric.tenant = other_tenant
        other_rubric.save()
        other_assignment = Assignment.objects.create(
            tenant=other_tenant,
            slug=assignment.slug,
            title=assignment.title,
            default_rubric=other_rubric,
        )
        emitters.run_finished(
            self._failed_cohort(other_tenant, other_assignment, other_rubric, 1)[0]
        )

        assert Notification.objects.filter(tenant=tenant).count() == 1
        assert Notification.objects.filter(tenant=other_tenant).count() == 1


class TestSummary:
    def _seed(self, tenant, user):
        for severity, count in (
            (events.NotificationSeverity.INFO, 3),
            (events.NotificationSeverity.ERROR, 2),
            (events.NotificationSeverity.CRITICAL, 1),
        ):
            for index in range(count):
                services.emit(
                    tenant=tenant,
                    event_type=events.RUN_COMPLETED,
                    title=f"{severity} {index}",
                    severity=severity,
                    recipient=user,
                    group=f"{severity}-{index}",
                )
        services.emit(
            tenant=tenant,
            event_type=events.WEBHOOK_FAILING,
            title="endpoint down",
            severity=events.NotificationSeverity.ERROR,
            group="tenant-wide",
        )

    def test_the_counts_are_right(self, tenant, user):
        self._seed(tenant, user)
        summary = services.unread_summary(tenant, user)

        assert summary["unread"] == 7
        assert summary["by_severity"] == {"info": 3, "warning": 0, "error": 3, "critical": 1}
        assert summary["highest_severity"] == "critical"
        assert summary["latest_at"] is not None

    def test_reading_one_removes_it_from_the_badge(self, tenant, user):
        self._seed(tenant, user)
        target = Notification.objects.filter(
            tenant=tenant, severity=events.NotificationSeverity.CRITICAL
        ).first()
        services.mark_read(tenant, user, target.id)

        summary = services.unread_summary(tenant, user)
        assert summary["unread"] == 6
        assert summary["by_severity"]["critical"] == 0
        assert summary["highest_severity"] == "error"

    def test_the_summary_is_a_single_query(self, tenant, user, django_assert_num_queries):
        self._seed(tenant, user)
        with django_assert_num_queries(1):
            services.unread_summary(tenant, user)

    def test_the_endpoint_touches_the_table_once(self, client, tenant, user):
        self._seed(tenant, user)
        with CaptureQueriesContext(connection) as captured:
            response = client.get("/api/v1/notifications/summary/", **headers(tenant))
        assert response.status_code == 200
        assert response.json()["unread"] == 7

        touching = [
            q for q in captured.captured_queries if "notifications_notification" in q["sql"]
        ]
        assert len(touching) == 1, [q["sql"] for q in touching]


class TestFeedApi:
    def test_the_feed_paginates_and_filters(self, client, tenant, user):
        services.emit(
            tenant=tenant,
            event_type=events.RUN_COMPLETED,
            title="graded",
            recipient=user,
            group="a",
        )
        held = services.emit(
            tenant=tenant,
            event_type=events.RUN_NEEDS_REVIEW,
            title="held",
            recipient=user,
            group="b",
        )
        services.mark_read(tenant, user, held.id)

        payload = client.get("/api/v1/notifications/", **headers(tenant)).json()
        assert payload["count"] == 2
        assert {row["event_type"] for row in payload["results"]} == {
            events.RUN_COMPLETED,
            events.RUN_NEEDS_REVIEW,
        }

        unread = client.get("/api/v1/notifications/?unread=true", **headers(tenant)).json()
        assert [row["event_type"] for row in unread["results"]] == [events.RUN_COMPLETED]

        by_event = client.get(
            f"/api/v1/notifications/?event_type={events.RUN_NEEDS_REVIEW}", **headers(tenant)
        ).json()
        assert [row["title"] for row in by_event["results"]] == ["held"]

    def test_a_row_carries_everything_the_console_routes_on(self, client, tenant, user):
        services.emit(
            tenant=tenant,
            event_type=events.RUN_COMPLETED,
            title="graded",
            recipient=user,
            target=tenant,
            target_path="/runs/abc",
            group="a",
        )
        row = client.get("/api/v1/notifications/", **headers(tenant)).json()["results"][0]

        assert row["target"] == {"type": "tenant", "id": str(tenant.id), "path": "/runs/abc"}
        assert row["is_read"] is False
        assert row["count"] == 1

    def test_marking_read_is_idempotent(self, client, tenant, user):
        notification = services.emit(
            tenant=tenant,
            event_type=events.RUN_COMPLETED,
            title="graded",
            recipient=user,
            group="a",
        )
        url = f"/api/v1/notifications/{notification.id}/read/"

        first = client.post(url, **headers(tenant))
        assert first.status_code == 200
        assert first.json()["read_at"] is not None

        second = client.post(url, **headers(tenant))
        assert second.status_code == 200
        assert second.json()["read_at"] == first.json()["read_at"]

    def test_read_all_reports_what_it_moved(self, client, tenant, user):
        for index in range(3):
            services.emit(
                tenant=tenant,
                event_type=events.RUN_COMPLETED,
                title=f"graded {index}",
                recipient=user,
                group=str(index),
            )

        response = client.post("/api/v1/notifications/read-all/", **headers(tenant))
        assert response.json() == {"marked_read": 3}
        assert client.post("/api/v1/notifications/read-all/", **headers(tenant)).json() == {
            "marked_read": 0
        }

    def test_anonymous_requests_are_rejected(self):
        assert APIClient().get("/api/v1/notifications/").status_code in (401, 403)


class TestTenantIsolation:
    def _foreign(self, other_tenant, other_user):
        return services.emit(
            tenant=other_tenant,
            event_type=events.RUN_COMPLETED,
            title="not yours",
            recipient=other_user,
            group="a",
        )

    def test_another_tenants_notification_is_absent_from_the_feed(
        self, client, tenant, other_tenant, other_user
    ):
        self._foreign(other_tenant, other_user)
        payload = client.get("/api/v1/notifications/", **headers(tenant)).json()
        assert payload["count"] == 0

    def test_reading_another_tenants_notification_is_a_404(
        self, client, tenant, other_tenant, other_user
    ):
        foreign = self._foreign(other_tenant, other_user)
        response = client.post(f"/api/v1/notifications/{foreign.id}/read/", **headers(tenant))
        assert response.status_code == 404
        foreign.refresh_from_db()
        assert foreign.read_at is None

    def test_read_all_stops_at_the_tenant_boundary(
        self, client, tenant, user, other_tenant, other_user
    ):
        foreign = self._foreign(other_tenant, other_user)
        services.emit(
            tenant=tenant,
            event_type=events.RUN_COMPLETED,
            title="yours",
            recipient=user,
            group="a",
        )

        assert client.post("/api/v1/notifications/read-all/", **headers(tenant)).json() == {
            "marked_read": 1
        }
        foreign.refresh_from_db()
        assert foreign.read_at is None

    def test_one_users_feed_excludes_anothers(self, tenant, user, other_user):
        Membership.objects.create(tenant=tenant, user=other_user, role=Role.GRADER)
        services.emit(
            tenant=tenant,
            event_type=events.RUN_COMPLETED,
            title="theirs",
            recipient=other_user,
            group="a",
        )
        services.emit(
            tenant=tenant,
            event_type=events.WEBHOOK_FAILING,
            title="everyone's",
            group="b",
        )

        visible = Notification.objects.filter(tenant=tenant).visible_to(user)
        assert [row.title for row in visible] == ["everyone's"]


class TestPreferences:
    def test_a_new_user_gets_the_catalogue_defaults_with_no_rows(self, tenant, user):
        resolved = services.preferences_for(tenant, user)

        assert {row["event_type"] for row in resolved} == set(events.EVENT_TYPES)
        assert all(row["is_default"] for row in resolved)
        assert NotificationPreference.objects.count() == 0

    def test_switching_in_app_off_suppresses_the_notification(
        self, submission, rubric, tenant, user
    ):
        force_review(rubric)
        NotificationPreference.objects.create(
            tenant=tenant, recipient=user, event_type=events.RUN_NEEDS_REVIEW, in_app=False
        )

        run = run_evaluation(
            create_run(submission=submission, rubric=rubric, triggered_by=user)
        )
        assert run.status == RunStatus.NEEDS_REVIEW
        assert Notification.objects.filter(tenant=tenant).count() == 0

    def test_a_preference_is_scoped_to_one_tenant(self, tenant, other_tenant, user):
        NotificationPreference.objects.create(
            tenant=tenant, recipient=user, event_type=events.RUN_COMPLETED, in_app=False
        )

        assert (
            services.emit(
                tenant=tenant, event_type=events.RUN_COMPLETED, title="x", recipient=user
            )
            is None
        )
        assert (
            services.emit(
                tenant=other_tenant, event_type=events.RUN_COMPLETED, title="x", recipient=user
            )
            is not None
        )

    def test_a_tenant_wide_notification_ignores_one_persons_preference(self, tenant, user):
        NotificationPreference.objects.create(
            tenant=tenant, recipient=user, event_type=events.WEBHOOK_FAILING, in_app=False
        )
        assert (
            services.emit(tenant=tenant, event_type=events.WEBHOOK_FAILING, title="down")
            is not None
        )

    def test_the_api_round_trips_and_drops_rows_that_match_the_default(
        self, client, tenant, user
    ):
        response = client.get("/api/v1/notifications/preferences/", **headers(tenant))
        assert response.status_code == 200
        assert len(response.json()["preferences"]) == len(events.EVENT_TYPES)

        saved = client.put(
            "/api/v1/notifications/preferences/",
            {
                "preferences": [
                    {"event_type": events.RUN_COMPLETED, "in_app": False, "push": False}
                ]
            },
            format="json",
            **headers(tenant),
        )
        assert saved.status_code == 200
        stored = {row["event_type"]: row for row in saved.json()["preferences"]}
        assert stored[events.RUN_COMPLETED]["in_app"] is False
        assert stored[events.RUN_COMPLETED]["is_default"] is False
        assert NotificationPreference.objects.count() == 1

        client.put(
            "/api/v1/notifications/preferences/",
            {
                "preferences": [
                    {"event_type": events.RUN_COMPLETED, "in_app": True, "push": False}
                ]
            },
            format="json",
            **headers(tenant),
        )
        assert NotificationPreference.objects.count() == 0

    def test_an_unknown_event_type_is_refused(self, client, tenant):
        response = client.put(
            "/api/v1/notifications/preferences/",
            {"preferences": [{"event_type": "run.exploded", "in_app": True, "push": True}]},
            format="json",
            **headers(tenant),
        )
        assert response.status_code == 400


class TestRetention:
    def _aged(self, tenant, *, title, days, read: bool):
        notification = services.emit(
            tenant=tenant, event_type=events.RUN_COMPLETED, title=title, group=title
        )
        when = timezone.now() - timedelta(days=days)
        Notification.objects.filter(pk=notification.pk).update(
            created_at=when, last_occurred_at=when, read_at=when if read else None
        )
        return notification

    def test_it_deletes_what_it_should_and_keeps_what_it_should(self, tenant):
        old_read = self._aged(tenant, title="old-read", days=60, read=True)
        recent_read = self._aged(tenant, title="recent-read", days=5, read=True)
        old_unread = self._aged(tenant, title="old-unread", days=400, read=False)
        middling_unread = self._aged(tenant, title="middling-unread", days=60, read=False)

        removed = prune_notifications(read_after_days=30, unread_after_days=180)
        assert removed == {"read": 1, "unread": 1}

        surviving = set(Notification.objects.values_list("id", flat=True))
        assert surviving == {recent_read.id, middling_unread.id}
        assert old_read.id not in surviving
        assert old_unread.id not in surviving

    def test_the_defaults_come_from_settings(self, tenant, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "NOTIFICATION_READ_RETENTION_DAYS": 1,
            "NOTIFICATION_UNREAD_RETENTION_DAYS": 2,
        }
        self._aged(tenant, title="read-yesterday", days=2, read=True)
        self._aged(tenant, title="unread-last-week", days=7, read=False)

        assert prune_notifications() == {"read": 1, "unread": 1}
        assert Notification.objects.count() == 0


class TestExportEmitter:
    def test_a_failed_export_job_notifies_the_person_who_asked_for_it(
        self, tenant, assignment, user
    ):
        from gradellm.exports.models import ExportJob
        from gradellm.exports.tasks import build_export_archive

        job = ExportJob.objects.create(
            tenant=tenant,
            assignment=assignment,
            formats=["no.such.format"],
            requested_by=user,
        )
        build_export_archive(str(job.id))

        job.refresh_from_db()
        assert job.status == ExportJob.Status.FAILED

        notification = Notification.objects.get(tenant=tenant)
        assert notification.event_type == events.EXPORT_FAILED
        assert notification.recipient == user
        assert notification.target_id == str(job.id)
        assert notification.target_path == f"/exports?job={job.id}"

    def test_a_ready_export_job_notifies(self, tenant, assignment, submission, rubric, user):
        from gradellm.exports.models import ExportJob
        from gradellm.exports.tasks import build_export_archive

        run_evaluation(create_run(submission=submission, rubric=rubric))
        Notification.objects.all().delete()

        job = ExportJob.objects.create(
            tenant=tenant, assignment=assignment, formats=["cohort.csv"], requested_by=user
        )
        build_export_archive(str(job.id))
        job.refresh_from_db()
        assert job.status == ExportJob.Status.READY

        notification = Notification.objects.get(tenant=tenant)
        assert notification.event_type == events.EXPORT_READY
        assert notification.severity == events.NotificationSeverity.INFO


class TestWebhookEmitter:
    def _connection(self, tenant):
        from gradellm.integrations.base import BaseConnector, connector_registry
        from gradellm.integrations.models import Connection

        class BrokenConnector(BaseConnector):
            name = "broken-source"
            is_source = True
            supports_webhook = True

            def handle_webhook(self, connection, *, headers, body):
                raise RuntimeError("the upstream parser died")

        connector_registry.register("broken-source", BrokenConnector(), override=True)
        return Connection.objects.create(
            tenant=tenant, connector="broken-source", label="pushes"
        )

    def test_one_failure_is_not_news_but_three_are(self, tenant):
        from gradellm.integrations.base import connector_registry
        from gradellm.integrations.webhooks.framework import FAILURE_THRESHOLD, receive

        connection = self._connection(tenant)
        try:
            for index in range(FAILURE_THRESHOLD - 1):
                receive(
                    connection.id,
                    headers={"x-gradellm-event": "push"},
                    body=b'{"n":%d}' % index,
                )
            assert Notification.objects.filter(tenant=tenant).count() == 0

            for index in range(3):
                receive(
                    connection.id,
                    headers={"x-gradellm-event": "push"},
                    body=b'{"n":%d}' % (index + 10),
                )
        finally:
            connector_registry.unregister("broken-source")

        notification = Notification.objects.get(
            tenant=tenant, event_type=events.WEBHOOK_FAILING
        )
        assert notification.count == 3
        assert notification.recipient_id is None
        assert notification.target_path == f"/integrations?connection={connection.id}"


class TestSpendEmitter:
    def test_crossing_a_threshold_warns_once_a_day(self, tenant, submission, rubric):
        tenant.settings = {**(tenant.settings or {}), "daily_budget_usd": 10.0}
        tenant.save(update_fields=["settings"])

        EvaluationRun.objects.create(
            tenant=tenant,
            submission=submission,
            rubric=rubric,
            status=RunStatus.NEEDS_REVIEW,
            total_cost_usd="9.00",
        )

        create_run(submission=submission, rubric=rubric)
        create_run(submission=submission, rubric=rubric)

        rows = list(
            Notification.objects.filter(tenant=tenant, event_type=events.SPEND_THRESHOLD)
        )
        assert len(rows) == 1
        assert rows[0].count == 2
        assert rows[0].payload["threshold"] == 80
        assert rows[0].severity == events.NotificationSeverity.WARNING

    def test_a_tenant_with_no_budget_is_never_warned(self, tenant, submission, rubric):
        create_run(submission=submission, rubric=rubric)
        assert Notification.objects.filter(event_type=events.SPEND_THRESHOLD).count() == 0


class TestPush:
    def test_a_pushed_notification_reaches_a_subscribed_sink(self, tenant):
        from gradellm.integrations.base import BaseConnector, DeliveryResult, connector_registry
        from gradellm.integrations.models import Connection

        delivered: list[dict] = []

        class RecordingSink(BaseConnector):
            name = "recording-sink"
            is_sink = True
            events = (events.WEBHOOK_FAILING,)

            def deliver(self, connection, *, event, payload):
                delivered.append({"event": event, "payload": payload})
                return DeliveryResult(delivered=True)

        connector_registry.register("recording-sink", RecordingSink(), override=True)
        Connection.objects.create(
            tenant=tenant,
            connector="recording-sink",
            label="ops",
            subscribed_events=[events.WEBHOOK_FAILING],
        )
        try:
            notification = services.emit(
                tenant=tenant,
                event_type=events.WEBHOOK_FAILING,
                title="endpoint down",
                body="three failures",
                group="conn",
            )
            push_notification(str(notification.id))
        finally:
            connector_registry.unregister("recording-sink")

        assert len(delivered) == 1
        assert delivered[0]["event"] == events.WEBHOOK_FAILING
        assert delivered[0]["payload"]["title"] == "endpoint down"

    def test_a_push_with_nothing_subscribed_is_a_no_op(self, tenant):
        notification = services.emit(
            tenant=tenant, event_type=events.WEBHOOK_FAILING, title="down", group="conn"
        )
        assert push_notification(str(notification.id)) == {
            "notification": str(notification.id),
            "delivered": 0,
        }

    def test_push_is_dispatched_only_when_the_event_asks_for_it(
        self, tenant, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks() as quiet:
            services.emit(
                tenant=tenant, event_type=events.RUN_COMPLETED, title="graded", group="a"
            )
        assert quiet == []

        with django_capture_on_commit_callbacks() as loud:
            services.emit(
                tenant=tenant, event_type=events.WEBHOOK_FAILING, title="down", group="b"
            )
        assert len(loud) == 1

    def test_a_recipient_can_turn_push_off(
        self, tenant, user, django_capture_on_commit_callbacks
    ):
        NotificationPreference.objects.create(
            tenant=tenant,
            recipient=user,
            event_type=events.WEBHOOK_FAILING,
            in_app=True,
            push=False,
        )
        with django_capture_on_commit_callbacks() as callbacks:
            services.emit(
                tenant=tenant,
                event_type=events.WEBHOOK_FAILING,
                title="down",
                recipient=user,
                group="b",
            )
        assert callbacks == []
        assert Notification.objects.filter(tenant=tenant).count() == 1

    def test_a_folded_occurrence_does_not_push_again(
        self, tenant, django_capture_on_commit_callbacks
    ):
        with django_capture_on_commit_callbacks() as callbacks:
            for _ in range(5):
                services.emit(
                    tenant=tenant, event_type=events.WEBHOOK_FAILING, title="down", group="b"
                )
        assert len(callbacks) == 1
        assert Notification.objects.get(tenant=tenant).count == 5

    def test_a_push_for_a_pruned_notification_is_not_an_error(self, tenant):
        import uuid

        result = push_notification(str(uuid.uuid4()))
        assert result["delivered"] == 0


class TestEmitContract:
    def test_emit_never_raises(self, tenant):
        assert (
            services.emit(
                tenant=tenant,
                event_type=events.RUN_COMPLETED,
                title="graded",
                payload={"finished": object()},
            )
            is None
        )
        assert Notification.objects.count() == 0

    def test_a_failed_emit_leaves_the_transaction_usable(self, tenant):
        assert services.emit(tenant=tenant, event_type=events.RUN_COMPLETED, title=None) is None
        assert Tenant.objects.filter(pk=tenant.pk).exists()

    def test_an_unknown_event_type_still_lands_in_the_feed(self, tenant):
        notification = services.emit(
            tenant=tenant, event_type="plugin.something", title="a plugin said so"
        )
        assert notification is not None
        assert notification.severity == events.NotificationSeverity.INFO
