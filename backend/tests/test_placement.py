from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from django.conf import settings

from gradellm.evaluation.placement import (
    POOL_QUEUE,
    pool_for_workers,
    queue_for_pool,
    queue_for_run,
)
from gradellm.workers.base import POOLS, worker_registry

REPO = Path(settings.BASE_DIR).parent


def routed_queues() -> set[str]:
    queues = {route["queue"] for route in settings.CELERY_TASK_ROUTES.values()}
    queues.add(settings.CELERY_TASK_DEFAULT_QUEUE)
    queues.update(POOL_QUEUE.values())
    return queues


def test_every_worker_declares_a_pool_that_exists():
    for worker in worker_registry.all():
        assert worker.pool in POOLS, f"{worker.name} declares pool {worker.pool!r}"


def test_anything_that_needs_a_sandbox_runs_in_a_sandbox_pool():
    sandboxed = {"sandbox.tests", "tests.defined", "judge.agentic", "agent.langgraph"}
    for name in sandboxed:
        worker = worker_registry.get(name)
        assert worker.pool in {"runner", "agent"}, f"{name} is in the {worker.pool} pool"


def test_the_judge_panel_runs_where_the_network_is():
    assert worker_registry.get("judge.panel").pool == "grader"


def test_static_analysis_stays_off_the_expensive_pools():
    for name in ("code.metrics", "doc.statistics", "sheet.inspect", "archive.inspect"):
        assert worker_registry.get(name).pool == "cpu"


def test_a_plan_is_placed_by_its_heaviest_step():
    registry = worker_registry
    assert pool_for_workers([registry.get("code.metrics")]) == "cpu"
    assert (
        pool_for_workers([registry.get("code.metrics"), registry.get("judge.panel")])
        == "grader"
    )
    assert (
        pool_for_workers([registry.get("judge.panel"), registry.get("sandbox.tests")])
        == "runner"
    )
    assert (
        pool_for_workers([registry.get("sandbox.tests"), registry.get("judge.agentic")])
        == "agent"
    )
    assert pool_for_workers([]) == "cpu"


def test_every_pool_maps_to_a_declared_queue():
    for pool in POOLS:
        assert queue_for_pool(pool) in settings.CELERY_QUEUES_IN_USE


@pytest.mark.django_db
def test_a_run_that_cannot_be_planned_still_goes_somewhere_real():
    class Broken:
        id = "00000000-0000-0000-0000-000000000000"

        @property
        def submission(self):
            raise RuntimeError("no submission")

    assert queue_for_run(Broken()) == POOL_QUEUE["cpu"]


@pytest.mark.django_db
def test_a_real_run_is_placed_on_the_queue_its_plan_needs(tenant, submission, rubric):
    from gradellm.evaluation.models import EvaluationRun

    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    assert queue_for_run(run) in settings.CELERY_QUEUES_IN_USE


def test_every_routed_queue_is_consumed_by_a_worker_in_compose():
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text())
    consumed: set[str] = set()
    for name, service in compose["services"].items():
        if not name.startswith("worker"):
            continue
        match = re.search(r"--queues=(\S+)", service.get("command", ""))
        if match:
            consumed.update(match.group(1).split(","))

    missing = routed_queues() - consumed
    assert not missing, f"nothing in docker-compose.yml consumes {sorted(missing)}"


def test_compose_workers_do_not_listen_on_queues_nothing_routes_to():
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text())
    consumed: set[str] = set()
    for name, service in compose["services"].items():
        if not name.startswith("worker"):
            continue
        match = re.search(r"--queues=(\S+)", service.get("command", ""))
        if match:
            consumed.update(match.group(1).split(","))

    phantom = consumed - routed_queues()
    assert not phantom, f"a worker waits on {sorted(phantom)}, which nothing sends to"


def test_only_the_sandbox_pool_gets_the_docker_socket():
    compose = yaml.safe_load((REPO / "docker-compose.yml").read_text())
    with_socket = {
        name
        for name, service in compose["services"].items()
        if name.startswith("worker")
        and any("docker.sock" in str(v) for v in service.get("volumes", []))
    }
    assert with_socket == {"worker-runner"}


def test_every_routed_queue_is_consumed_by_a_pool_in_the_chart():
    values = yaml.safe_load((REPO / "infra/helm/gradellm/values.yaml").read_text())
    consumed: set[str] = set()
    for pool in values["worker"]["pools"].values():
        consumed.update(str(pool["queues"]).split(","))

    missing = routed_queues() - consumed
    assert not missing, f"no pool in the chart consumes {sorted(missing)}"


def test_the_chart_has_no_pool_waiting_on_a_queue_nothing_routes_to():
    values = yaml.safe_load((REPO / "infra/helm/gradellm/values.yaml").read_text())
    consumed: set[str] = set()
    for pool in values["worker"]["pools"].values():
        consumed.update(str(pool["queues"]).split(","))

    phantom = consumed - routed_queues()
    assert not phantom, f"a pool waits on {sorted(phantom)}, which nothing sends to"


def test_the_pools_that_run_untrusted_code_are_scheduled_apart():
    values = yaml.safe_load((REPO / "infra/helm/gradellm/values.yaml").read_text())
    for name in ("runner", "agent"):
        pool = values["worker"]["pools"][name]
        assert pool.get("nodeSelector"), f"the {name} pool runs a stranger's code anywhere"
        assert pool.get("tolerations"), f"the {name} pool has no matching toleration"


def workflow_worker_queues() -> set[str]:
    workflow = (REPO / ".github/workflows/ci.yml").read_text()
    match = re.search(r"celery .*?worker.*?--queues=(\S+)", workflow, re.S)
    assert match, "no job in CI runs a worker, so nothing proves a task ever leaves the broker"
    return set(match.group(1).split(","))


def test_the_ci_worker_consumes_every_queue_something_is_routed_to():
    missing = routed_queues() - workflow_worker_queues()
    assert not missing, (
        f"the end-to-end job runs no consumer for {sorted(missing)}, so anything "
        "sent there waits forever and the run never finishes"
    )


def test_the_ci_worker_does_not_wait_on_a_queue_nothing_routes_to():
    phantom = workflow_worker_queues() - routed_queues()
    assert not phantom, f"the end-to-end job waits on {sorted(phantom)}, which nothing sends to"
