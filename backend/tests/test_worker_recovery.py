from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal
from threading import Barrier, Event
from unittest.mock import Mock

import pytest
from django.db import OperationalError as DatabaseUnavailable
from django.db import connection, connections, transaction
from kombu.exceptions import OperationalError

from gradellm.core.enums import RunStatus, StepStatus
from gradellm.evaluation import tasks
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import Orchestrator, run_evaluation
from gradellm.evaluation.services import create_run, dispatch_run, replay_run
from gradellm.notifications.models import Notification
from gradellm.scoring.models import Grade
from gradellm.tenancy.models import AuditLog

pytestmark = pytest.mark.django_db


class WorkerStopped(BaseException):
    pass


@pytest.mark.django_db(transaction=True)
def test_dispatch_receipt_survives_outage_and_keeps_attribution(
    submission, settings, monkeypatch
):
    from gradellm.spend.services import create_virtual_key

    settings.CELERY_TASK_ALWAYS_EAGER = False
    key = create_virtual_key(
        tenant=submission.tenant, name="grading", team="design"
    ).virtual_key
    send = Mock(side_effect=OperationalError("broker offline"))
    monkeypatch.setattr(tasks.execute_run, "apply_async", send)
    with transaction.atomic():
        run = create_run(
            submission=submission,
            options={"workers": ["judge.panel"]},
            enqueue=True,
            api_key=key.api_key,
        )
        send.assert_not_called()
        assert run.spend_attribution.virtual_key == key and run.awaiting_dispatch
    run.refresh_from_db()
    assert run.awaiting_dispatch and run.celery_task_id == str(run.pk)
    original_message = send.call_args
    assert original_message.kwargs["queue"] == run.pending_queue == "grader"
    assert original_message.kwargs["task_id"] == run.celery_task_id
    assert dispatch_run(run) == run.celery_task_id
    send.assert_called_once()
    send.side_effect = None
    assert tasks.dispatch_pending_runs.run() == 1
    assert send.call_args_list == [original_message, original_message]
    assert tasks.dispatch_pending_runs.run() == 0
    run.refresh_from_db()
    assert not run.awaiting_dispatch and run.pending_queue is None


@pytest.mark.django_db(transaction=True)
def test_rolled_back_request_cannot_publish_and_sync_runs_stay_local(
    submission, settings, monkeypatch
):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    send = Mock()
    monkeypatch.setattr(tasks.execute_run, "apply_async", send)
    sync_run = create_run(submission=submission)
    with pytest.raises(WorkerStopped), transaction.atomic():
        replay = replay_run(sync_run, enqueue=True)
        assert replay.awaiting_dispatch
        raise WorkerStopped
    assert not sync_run.replays.exists()
    assert tasks.dispatch_pending_runs.run() == 0
    send.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_competing_dispatchers_publish_one_message(submission, settings, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("exercises PostgreSQL row locks")
    settings.CELERY_TASK_ALWAYS_EAGER = False
    send = Mock(side_effect=OperationalError("offline"))
    monkeypatch.setattr(tasks.execute_run, "apply_async", send)
    run = create_run(submission=submission, enqueue=True)
    send.reset_mock(side_effect=True)
    start = Barrier(2, timeout=10)

    def publish():
        try:
            start.wait()
            return tasks.dispatch_pending_runs.run()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(publish) for _ in range(2)]
        assert sorted(f.result(timeout=10) for f in futures) == [0, 1]
    assert send.call_count == 1 and send.call_args.kwargs["task_id"] == run.celery_task_id


@pytest.mark.django_db(transaction=True)
def test_cancel_while_broker_is_unavailable(submission, settings, monkeypatch):
    from gradellm.actions.lifecycle import cancel

    settings.CELERY_TASK_ALWAYS_EAGER = False
    send = Mock(side_effect=OperationalError("unavailable"))
    monkeypatch.setattr(tasks.execute_run, "apply_async", send)
    revoke = Mock()
    monkeypatch.setattr("gradellm.actions.lifecycle._revoke", revoke)
    run = create_run(submission=submission, enqueue=True)
    outcome = cancel(run=run, actor=None, reason="Course exercise withdrawn")
    assert outcome.stopped and not outcome.revoked
    revoke.assert_not_called()
    assert tasks.dispatch_pending_runs.run() == 0 and send.call_count == 1
    assert tasks.execute_run.run(str(run.pk))["skipped"]
    run.refresh_from_db()
    assert (
        run.status == RunStatus.CANCELLED
        and run.pending_queue is None
        and not run.steps.exists()
    )


@pytest.mark.django_db(transaction=True)
def test_republishing_after_a_lost_ack_finishes_one_grade(submission, settings, monkeypatch):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    messages = []

    def accept_message(**message):
        messages.append(message)
        if len(messages) == 1:
            raise OperationalError("connection closed before acknowledgement")

    monkeypatch.setattr(tasks.execute_run, "apply_async", accept_message)
    monkeypatch.setattr(tasks.maybe_release_grade, "delay", Mock())
    monkeypatch.setattr(tasks.notify_review_needed, "delay", Mock())
    run = create_run(
        submission=submission,
        options={"workers": ["judge.panel"], "judges": ["heuristic"], "no_cache": True},
        enqueue=True,
    )
    assert run.awaiting_dispatch
    assert tasks.dispatch_pending_runs.run() == 1 and messages[0] == messages[1]
    for message in messages:
        tasks.execute_run.run(*message["args"])
    assert Grade.objects.filter(run=run).count() == 1
    assert set(run.steps.values_list("attempts", flat=True)) == {1}


@pytest.fixture
def panel_run(submission, rubric):
    return create_run(
        submission=submission,
        rubric=rubric,
        options={
            "workers": ["judge.panel"],
            "judges": ["heuristic"],
            "no_cache": True,
            "budget_usd": 2,
        },
    )


def test_redelivery_resumes_original_plan_and_remaining_budget(panel_run, monkeypatch):
    commit = Orchestrator._commit_step

    def stop_after_commit(self, step, drafts, result, duration):
        result = replace(result, cost_usd=0.25, tokens_used=175)
        commit(self, step, drafts, result, duration)
        raise WorkerStopped

    with monkeypatch.context() as patch:
        patch.setattr(Orchestrator, "_commit_step", stop_after_commit)
        with pytest.raises(WorkerStopped):
            run_evaluation(panel_run)

    panel_run.refresh_from_db()
    started, manifest = panel_run.started_at, panel_run.manifest
    steps = list(panel_run.steps.values_list("id", flat=True))
    completed = panel_run.steps.get(status=StepStatus.SUCCEEDED)
    evidence = set(completed.evidence.values_list("id", flat=True))
    assert evidence and len(steps) > 1
    contexts = []
    context_for = Orchestrator._context_for

    def capture_remaining(self, step, outputs):
        context = context_for(self, step, outputs)
        contexts.append((context.budget_usd, outputs.get(completed.worker)))
        return context

    monkeypatch.setattr(Orchestrator, "_context_for", capture_remaining)
    run_evaluation(panel_run)
    panel_run.refresh_from_db()
    assert contexts[0] == (1.75, completed.output)
    assert panel_run.started_at == started and panel_run.manifest == manifest
    assert list(panel_run.steps.values_list("id", flat=True)) == steps
    assert set(completed.evidence.values_list("id", flat=True)) == evidence
    assert set(panel_run.steps.values_list("attempts", flat=True)) == {1}
    assert panel_run.total_tokens == 175
    assert panel_run.total_cost_usd == Decimal("0.25")


@pytest.mark.parametrize("attempts", [1, 2])
def test_an_interrupted_step_obeys_the_attempt_limit(panel_run, attempts):
    orchestrator = Orchestrator(panel_run)
    first, *_ = orchestrator._persist_plan(orchestrator.plan())
    first.status, first.attempts = StepStatus.RUNNING, attempts
    first.save()
    run_evaluation(panel_run)
    first.refresh_from_db()
    assert first.attempts == 2
    if attempts == 1:
        assert first.status == StepStatus.SUCCEEDED
    else:
        assert first.status == StepStatus.FAILED
        assert first.evidence.get(kind="error").weight == 0


def test_database_disconnect_does_not_finish_the_run(panel_run, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(
            Orchestrator,
            "_commit_step",
            Mock(side_effect=DatabaseUnavailable("lost connection")),
        )
        with pytest.raises(DatabaseUnavailable):
            run_evaluation(panel_run)
    panel_run.refresh_from_db()
    assert panel_run.status == RunStatus.RUNNING
    step = panel_run.steps.get(status=StepStatus.RUNNING)
    assert step.attempts == 1 and not step.evidence.exists()
    run_evaluation(panel_run)
    step.refresh_from_db()
    assert step.status == StepStatus.SUCCEEDED and step.attempts == 2


def test_crash_during_aggregation_leaves_no_partial_grade(panel_run, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(
            "gradellm.feedback.generator.generate_feedback", Mock(side_effect=WorkerStopped)
        )
        with pytest.raises(WorkerStopped):
            run_evaluation(panel_run, queue_followup=True)
    panel_run.refresh_from_db()
    assert not Grade.objects.filter(run=panel_run).exists()
    assert panel_run.pending_followup is None and panel_run.status == RunStatus.RUNNING
    assert set(panel_run.steps.values_list("status", flat=True)) == {StepStatus.SUCCEEDED}
    run_evaluation(panel_run, queue_followup=True)
    assert panel_run.grade and panel_run.pending_followup == panel_run.status
    assert set(panel_run.steps.values_list("attempts", flat=True)) == {1}


@pytest.mark.parametrize("redeliver", [True, False], ids=["redelivery", "periodic-dispatch"])
def test_review_handoff_survives_broker_failure(panel_run, monkeypatch, redeliver):
    panel_run.rubric.review_confidence_threshold = 1
    panel_run.rubric.save()
    run_id = str(panel_run.pk)
    with monkeypatch.context() as patch:
        publish = Mock(side_effect=OperationalError("broker unavailable"))
        patch.setattr(tasks.notify_review_needed, "delay", publish)
        with pytest.raises(OperationalError):
            tasks.execute_run.apply(args=[run_id], retries=3, throw=True)
    panel_run.refresh_from_db()
    assert panel_run.status == panel_run.pending_followup == RunStatus.NEEDS_REVIEW
    steps = list(panel_run.steps.values_list("id", "attempts"))
    connector = Mock(return_value=1)
    monkeypatch.setattr("gradellm.integrations.registry.notify_connectors", connector)
    monkeypatch.setattr(tasks.notify_review_needed, "delay", tasks.notify_review_needed.run)
    if redeliver:
        assert tasks.execute_run.run(run_id)["skipped"]
    else:
        assert tasks.dispatch_pending_followups.run() == 1
    assert tasks.dispatch_pending_followups.run() == 0
    assert tasks.notify_review_needed.run(run_id)["notified"] == 0
    panel_run.refresh_from_db()
    assert panel_run.pending_followup is None
    assert list(panel_run.steps.values_list("id", "attempts")) == steps
    assert Notification.objects.get(target_id=run_id).count == 1
    assert AuditLog.objects.filter(action="run.needs_review", target_id=run_id).count() == 1
    connector.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_concurrent_delivery_grades_once(panel_run, monkeypatch):
    first_started, second_started, resume = Event(), Event(), Event()
    execute_steps = Orchestrator._execute_steps
    calls = []

    def pause_first(self, steps):
        calls.append(self.run.pk)
        first_started.set()
        assert resume.wait(10)
        return execute_steps(self, steps)

    monkeypatch.setattr(Orchestrator, "_execute_steps", pause_first)

    def deliver(started):
        try:
            run = EvaluationRun.objects.get(pk=panel_run.pk)
            started.set()
            return run_evaluation(run).grade.pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(deliver, Event())
        try:
            assert first_started.wait(10)
            second = pool.submit(deliver, second_started)
            assert second_started.wait(10)
        finally:
            resume.set()
        assert first.result(timeout=20) == second.result(timeout=20)
    assert calls == [panel_run.pk]
    assert set(panel_run.steps.values_list("attempts", flat=True)) == {1}
