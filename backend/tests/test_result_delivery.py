from uuid import uuid4

import pytest
from celery.exceptions import Retry
from django.db import transaction

from gradellm.actions.review import release
from gradellm.configuration.policy import apply_release
from gradellm.configuration.services import save_configuration
from gradellm.core.enums import RunStatus
from gradellm.core.exceptions import TransientError
from gradellm.evaluation.models import EvaluationRun
from gradellm.integrations.base import DeliveryResult, FetchedSubmission, connector_registry
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.registry import notify_connectors
from gradellm.integrations.tasks import ingest_fetched, notify_submission_received
from gradellm.notifications.emitters import run_finished
from gradellm.notifications.models import Notification
from gradellm.scoring.models import Grade
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.tenancy.models import Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture
def deliveries(monkeypatch):
    received = []

    def capture(connection, *, event, payload):
        received.append((connection.label, event, payload))
        return DeliveryResult(delivered=True)

    for name in ("webhook", "canvas", "google_classroom", "github"):
        monkeypatch.setattr(connector_registry.get(name), "deliver", capture)
    return received


def _connection(assignment, connector, label, **config):
    return Connection.objects.create(
        tenant=assignment.tenant,
        label=label,
        connector=connector,
        subscribed_events=["grade.released", "run.completed", "submission.received"],
        config={"default_assignment": assignment.slug, "auto_evaluate": False, **config},
    )


def _graded(submission, rubric):
    run = EvaluationRun.objects.create(
        tenant=submission.tenant,
        submission=submission,
        rubric=rubric,
        status=RunStatus.COMPLETED,
    )
    Grade.objects.create(
        tenant=submission.tenant,
        run=run,
        total_points=8,
        max_points=10,
        passed=True,
        letter="B",
        confidence=0.99,
    )
    return run


def test_assignment_filter_is_applied_before_dispatch(
    assignment,
    rubric,
    deliveries,
    django_capture_on_commit_callbacks,
):
    local = _connection(
        assignment, "webhook", "local", delivery_assignments=[str(assignment.id)]
    )
    _connection(assignment, "webhook", "other", delivery_assignments=[str(uuid4())])
    _connection(assignment, "webhook", "invalid", delivery_assignments="bad")
    with django_capture_on_commit_callbacks(execute=True):
        submission = ingest_submission(
            tenant=assignment.tenant,
            assignment=assignment,
            files=[IncomingFile(path="answer.txt", data=b"work")],
        )
        assert not deliveries
    assert [(label, event) for label, event, _ in deliveries] == [
        ("local", "submission.received")
    ]
    run = _graded(submission, rubric)
    assert notify_connectors(assignment.tenant, event="run.completed", payload={}) == 0
    assert (
        notify_connectors(
            assignment.tenant, event="run.completed", payload={"run_id": str(run.id)}
        )
        == 1
    )
    assert SyncLog.objects.filter(connection=local, succeeded=True).count() == 2


def test_receipts_enqueue_after_commit_and_keep_each_attempt(
    assignment, deliveries, monkeypatch, django_capture_on_commit_callbacks
):
    queued = []
    monkeypatch.setattr(notify_submission_received, "delay", lambda *args: queued.append(args))
    _connection(assignment, "webhook", "local")
    other = Tenant.objects.create(slug="different", name="Another workspace")
    Connection.objects.create(
        tenant=other,
        label="foreign",
        connector="webhook",
        subscribed_events=["submission.received"],
    )

    def ingest():
        return ingest_submission(
            tenant=assignment.tenant,
            assignment=assignment,
            external_ref="same",
            files=[IncomingFile(path="answer.txt", data=b"work")],
        )

    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            ingest()
            transaction.set_rollback(True)
        first = ingest()
        second = ingest()
        assert first.pk == second.pk
        assert not queued
    assert not deliveries
    assert queued == [(str(assignment.tenant_id), str(first.pk), n) for n in (1, 2)]
    notify_submission_received.run(str(other.pk), str(first.pk), 1)
    for args in queued * 2:
        notify_submission_received.run(*args)
    assert [(label, payload["attempt"]) for label, _, payload in deliveries] == [
        ("local", 1),
        ("local", 2),
    ]


def test_receipt_publish_failure_does_not_fall_back_to_inline_delivery(
    assignment, deliveries, monkeypatch, django_capture_on_commit_callbacks
):
    def offline(*args):
        raise ConnectionError("broker unavailable")

    monkeypatch.setattr(notify_submission_received, "delay", offline)
    _connection(assignment, "webhook", "local")
    with django_capture_on_commit_callbacks(execute=True):
        submission = ingest_submission(
            tenant=assignment.tenant,
            assignment=assignment,
            files=[IncomingFile(path="answer.txt", data=b"work")],
        )
    assert submission.assets.exists()
    assert not deliveries


def test_receipt_retries_only_failed_destinations_and_rechecks_scope(
    assignment, monkeypatch, submission
):
    _connection(assignment, "webhook", "ok")
    failing = _connection(assignment, "webhook", "retry")
    observed = []

    def deliver(connection, *, event, payload):
        observed.append(connection.label)
        if connection.pk == failing.pk:
            raise TimeoutError("unavailable")
        return DeliveryResult(delivered=True)

    monkeypatch.setattr(connector_registry.get("webhook"), "deliver", deliver)
    args = (str(submission.tenant_id), str(submission.id), submission.attempt)
    retries = []

    def retry(**kwargs):
        retries.append(kwargs)
        return Retry()

    monkeypatch.setattr(notify_submission_received, "retry", retry)
    with pytest.raises(Retry):
        notify_submission_received.run(*args)
    assert observed == ["ok", "retry"]
    [scheduled] = retries
    assert scheduled["args"] == (*args, [str(failing.pk)])
    assert scheduled["countdown"] > 0
    assert SyncLog.objects.get(connection=failing).succeeded is False

    _connection(assignment, "webhook", "new subscriber")
    failing.config["delivery_assignments"] = [str(uuid4())]
    failing.save()
    notify_submission_received.run(*scheduled["args"])
    assert observed == ["ok", "retry"]


def test_receipt_retries_stop_at_the_limit(submission, monkeypatch):
    _connection(submission.assignment, "webhook", "offline")
    monkeypatch.setattr(
        connector_registry.get("webhook"), "deliver", lambda *a, **kw: DeliveryResult(False)
    )
    assert notify_submission_received.max_retries == 3
    with pytest.raises(TransientError):
        notify_submission_received.apply(
            args=(str(submission.tenant_id), str(submission.pk), submission.attempt),
            retries=notify_submission_received.max_retries,
            throw=True,
        )
    assert SyncLog.objects.get().succeeded is False


@pytest.mark.parametrize(
    ("provider", "external_ref", "address", "identifier"),
    [
        ("canvas", "canvas:8:101", "external_learner_id", "78"),
        ("google_classroom", "gclass:8:101", "external_submission_id", "101"),
    ],
)
@pytest.mark.parametrize("automatic", [False, True])
def test_release_addresses_only_the_verified_gradebook(
    provider,
    external_ref,
    address,
    identifier,
    automatic,
    assignment,
    rubric,
    deliveries,
    django_capture_on_commit_callbacks,
):
    source = _connection(assignment, provider, "source", assignment_id="8")
    _connection(assignment, provider, "other", assignment_id="77")
    _connection(assignment, "webhook", "staff")
    [submission] = ingest_fetched(
        source,
        [
            FetchedSubmission(
                external_ref=external_ref,
                assignment_ref="8",
                external_learner_id="78",
                files=[IncomingFile(path="answer.txt", data=b"work")],
            )
        ],
    )
    run = _graded(submission, rubric)
    if automatic:
        save_configuration(assignment.tenant, {"policy": {"auto_release": True}})
    with django_capture_on_commit_callbacks(execute=True):
        if automatic:
            assert apply_release(run).release
        else:
            release(run=run, actor=None, reason="Private review note")
    by_sink = {
        label: payload for label, event, payload in deliveries if event == "grade.released"
    }
    assert set(by_sink) == {"staff", "source"}
    assert by_sink["source"][address] == identifier
    assert by_sink["staff"]["assignment_id"] == str(assignment.pk)
    assert by_sink["staff"]["points"] == 8
    assert by_sink["staff"]["passed"] is True
    assert address not in by_sink["staff"]
    assert "reason" not in by_sink["staff"]
    assert "evidence" not in by_sink["staff"]
    submission.attempt += 1
    submission.save(update_fields=["attempt"])
    assert (
        notify_connectors(assignment.tenant, event="grade.released", payload=by_sink["staff"])
        == 1
    )
    assert deliveries[-1][0] == "staff"


@pytest.mark.parametrize(
    ("provider", "first_ref", "current_ref"),
    [
        ("canvas", "canvas:8:101", "canvas:8:101"),
        ("canvas", "canvas:8:101", "canvas:8:102"),
        ("google_classroom", "gclass:8:101", "gclass:8:101"),
    ],
)
def test_stale_release_cannot_overwrite_newer_lms_work(
    provider,
    first_ref,
    current_ref,
    assignment,
    rubric,
    deliveries,
    django_capture_on_commit_callbacks,
):
    source = _connection(assignment, provider, "source", assignment_id="8")
    other = _connection(assignment, provider, "other", assignment_id="8")
    _connection(assignment, "webhook", "staff")

    def imported(connection, ref, attempt):
        [submission] = ingest_fetched(
            connection,
            [
                FetchedSubmission(
                    external_ref=ref,
                    assignment_ref="8",
                    external_learner_id="78",
                    files=[IncomingFile(path="answer.txt", data=f"work {attempt}".encode())],
                    metadata={"attempt": attempt} if provider == "canvas" else {},
                )
            ],
        )
        return submission

    first = _graded(imported(source, first_ref, 1), rubric)
    current = _graded(imported(source, current_ref, 2), rubric)
    imported(other, current_ref, 3)
    forged = imported(source, current_ref, 4)
    forged.metadata["origin_signature"] = "forged"
    forged.save(update_fields=["metadata"])

    with django_capture_on_commit_callbacks(execute=True):
        release(run=current, actor=None, reason="Current grade")
        release(run=first, actor=None, reason="Delayed review")

    def released(label):
        return [p["run_id"] for target, _, p in deliveries if target == label]

    assert released("source") == [str(current.pk)]
    assert not released("other")
    assert released("staff") == [str(current.pk), str(first.pk)]


def _moodle_submission(source, metadata):
    [submission] = ingest_fetched(
        source,
        [
            FetchedSubmission(
                external_ref="moodle:8:101",
                assignment_ref="8",
                external_learner_id="78",
                files=[IncomingFile(path="answer.txt", data=b"work")],
                metadata=metadata,
            )
        ],
    )
    return submission


def test_moodle_release_targets_the_signed_attempt_even_after_resubmission(
    assignment, rubric, deliveries, monkeypatch, django_capture_on_commit_callbacks
):
    source = _connection(assignment, "moodle", "source", assignment_id="8")
    _connection(assignment, "webhook", "staff")
    writes = []

    def capture(connection, function, params):
        writes.append((function, params["userid"], params["attemptnumber"]))

    monkeypatch.setattr(connector_registry.get("moodle"), "_call", capture)
    first = _graded(_moodle_submission(source, {"attempt": 0}), rubric)
    later = _graded(_moodle_submission(source, {"attempt": "3"}), rubric)
    with django_capture_on_commit_callbacks(execute=True):
        release(run=later, actor=None, reason="Review complete")
        release(run=first, actor=None, reason="Earlier attempt")
    assert writes == [
        ("mod_assign_save_grade", "78", 3),
        ("mod_assign_save_grade", "78", 0),
    ]
    assert len(deliveries) == 2
    for _, _, payload in deliveries:
        assert "external_attempt" not in payload and "external_learner_id" not in payload


@pytest.mark.parametrize("attempt", [None, -1, "-1", True, 1.5, "bad"])
def test_moodle_never_falls_back_to_latest_or_event_attempt(assignment, attempt, monkeypatch):
    source = _connection(assignment, "moodle", "source", assignment_id="8")
    connector = connector_registry.get("moodle")
    writes = []
    monkeypatch.setattr(connector, "_call", lambda *args: writes.append(args))
    submission = _moodle_submission(source, {} if attempt is None else {"attempt": attempt})
    assert (
        notify_connectors(
            assignment.tenant,
            event="grade.released",
            payload={"submission_id": str(submission.pk), "attempt": 1, "external_attempt": 7},
        )
        == 0
    )
    result = connector.deliver(
        source,
        event="grade.released",
        payload={"external_learner_id": "78", "external_attempt": attempt},
    )
    assert not result.delivered
    assert not writes


def test_completed_runs_are_delivered_independently_of_inbox_grouping(
    assignment,
    rubric,
    deliveries,
    django_capture_on_commit_callbacks,
):
    source = _connection(assignment, "github", "repo", repository="org/project")
    _connection(assignment, "webhook", "staff")
    commit = "a" * 40
    [submission] = ingest_fetched(
        source,
        [
            FetchedSubmission(
                external_ref=f"gh:org/project:{commit}",
                metadata={"repository": "org/project", "commit": commit},
                files=[IncomingFile(path="answer.py", data=b"print(1)")],
            )
        ],
    )
    with django_capture_on_commit_callbacks(execute=True):
        for _ in range(2):
            run_finished(_graded(submission, rubric))
        assert not deliveries
    assert Notification.objects.get(event_type="run.completed").count == 2
    assert len(deliveries) == 4
    for label, event, payload in deliveries:
        assert event == "run.completed"
        if label == "repo":
            assert payload["commit"] == commit
            assert payload["passed"] is True
        else:
            assert "commit" not in payload
            assert "passed" not in payload
            assert "points" not in payload
