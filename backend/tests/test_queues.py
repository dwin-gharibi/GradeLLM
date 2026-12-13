from __future__ import annotations

import fnmatch

import pytest
from django.conf import settings

from config.celery import app


def registered_tasks() -> list[str]:
    app.loader.import_default_modules()
    app.autodiscover_tasks(force=True)
    return sorted(
        name for name in app.tasks if name.startswith("gradellm.") or name.startswith("config.")
    )


def route_for(task_name: str) -> str:
    for pattern, route in settings.CELERY_TASK_ROUTES.items():
        if fnmatch.fnmatch(task_name, pattern):
            return route["queue"]
    return settings.CELERY_TASK_DEFAULT_QUEUE


def test_there_are_tasks_to_route():
    assert registered_tasks(), "task autodiscovery found nothing"


@pytest.mark.parametrize("task_name", registered_tasks())
def test_every_task_lands_on_a_queue_a_worker_consumes(task_name):
    queue = route_for(task_name)
    assert (
        queue in settings.CELERY_QUEUES_IN_USE
    ), f"{task_name} routes to {queue!r}, which no worker pool consumes"


def test_every_route_names_a_task_that_exists():
    tasks = registered_tasks()
    for pattern in settings.CELERY_TASK_ROUTES:
        assert any(
            fnmatch.fnmatch(name, pattern) for name in tasks
        ), f"route {pattern!r} matches no registered task"


def test_evaluation_does_not_share_a_queue_with_polling():
    assert route_for("gradellm.evaluation.tasks.evaluate_submission") == "evaluation"
    assert route_for("gradellm.integrations.tasks.poll_connection") == "integrations"
    assert route_for("gradellm.integrations.tasks.notify_submission_received") == "integrations"


def test_prefetch_is_one_so_a_slow_task_does_not_hoard_a_batch():
    assert settings.CELERY_WORKER_PREFETCH_MULTIPLIER == 1


def test_acks_are_late_so_a_killed_worker_does_not_lose_a_run():
    assert settings.CELERY_TASK_ACKS_LATE is True
    assert settings.CELERY_TASK_REJECT_ON_WORKER_LOST is True
