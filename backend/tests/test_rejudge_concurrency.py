from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from importlib import import_module
from threading import Barrier, BrokenBarrierError

import pytest
from django.db import connection, connections

from gradellm import actions
from gradellm.core.enums import EvidenceKind, Modality, RunStatus, StepStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import Orchestrator
from gradellm.evidence.models import Evidence
from gradellm.scoring.models import Grade

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def graded_run(submission, rubric, monkeypatch):
    run = EvaluationRun.objects.create(
        tenant=submission.tenant,
        submission=submission,
        rubric=rubric,
        status=RunStatus.COMPLETED,
    )
    Grade.objects.create(tenant=run.tenant, run=run)
    monkeypatch.setattr(import_module("gradellm.actions.rejudge"), "_resolve_panel", list)
    return run


def _write_verdict(step):
    Evidence.objects.create(
        tenant=step.tenant,
        run=step.run,
        step=step,
        criterion=step.criterion,
        kind=EvidenceKind.JUDGMENT,
        modality=Modality.JUDGE,
        producer=step.worker,
        key="judge.quality",
        normalized_value=0.75,
    )
    step.status = StepStatus.SUCCEEDED
    step.save(update_fields=["status"])


def test_concurrent_rejudges_leave_one_active_verdict(graded_run, monkeypatch):
    if connection.vendor != "postgresql":
        pytest.skip("exercises concurrent PostgreSQL rejudging")
    start = Barrier(2, timeout=10)
    both_written = Barrier(2, timeout=1)

    def pause_after_verdict(self, step, **kwargs):
        assert not connection.in_atomic_block
        _write_verdict(step)
        with suppress(BrokenBarrierError):
            both_written.wait()
        return step

    monkeypatch.setattr(Orchestrator, "execute_step", pause_after_verdict)

    def review():
        try:
            run = EvaluationRun.objects.get(pk=graded_run.pk)
            start.wait()
            actions.rejudge(run=run, actor=None, judges=["fixture"], criteria=["quality"])
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(review) for _ in range(2)]
        for future in futures:
            future.result(timeout=20)

    judgments = graded_run.evidence.filter(kind=EvidenceKind.JUDGMENT, criterion__key="quality")
    assert judgments.count() == 2
    assert judgments.filter(superseded_by__isnull=True).count() == 1
    first, second = judgments.order_by("created_at")
    assert first.superseded_by_id == second.pk


def test_bulk_rejudge_does_not_hold_a_transaction_over_model_calls(graded_run, monkeypatch):
    observed = []

    def observe(self, step, **kwargs):
        observed.append(connection.in_atomic_block)
        _write_verdict(step)
        return step

    monkeypatch.setattr(Orchestrator, "execute_step", observe)
    [outcome] = actions.bulk_apply(
        tenant=graded_run.tenant,
        actor=None,
        action="rejudge",
        run_ids=[graded_run.pk],
        params={"judges": ["fixture"], "criteria": ["quality"]},
    )
    assert outcome.ok, outcome.detail
    assert observed == [False]
