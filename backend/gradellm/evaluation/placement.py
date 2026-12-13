from __future__ import annotations

import structlog

from gradellm.workers.base import POOL_WEIGHT, POOLS

logger = structlog.get_logger(__name__)

POOL_QUEUE: dict[str, str] = {
    "cpu": "evaluation",
    "grader": "grader",
    "runner": "runner",
    "agent": "agent",
}

DEFAULT_POOL = "cpu"


def pool_for_workers(workers) -> str:
    pools = [
        getattr(worker, "pool", DEFAULT_POOL)
        for worker in workers
        if getattr(worker, "pool", DEFAULT_POOL) in POOLS
    ]
    return max(pools, key=POOL_WEIGHT.__getitem__) if pools else DEFAULT_POOL


def pool_for_plan(plan) -> str:
    return pool_for_workers(step.worker for step in getattr(plan, "steps", ()))


def queue_for_pool(pool: str) -> str:
    return POOL_QUEUE.get(pool, POOL_QUEUE[DEFAULT_POOL])


def queue_for_run(run) -> str:
    try:
        pool = pool_for_plan(_plan_for(run))
    except Exception as exc:
        logger.warning(
            "placement.plan_failed",
            run=str(getattr(run, "id", "")),
            error=f"{type(exc).__name__}: {exc}",
        )
        return queue_for_pool(DEFAULT_POOL)
    return queue_for_pool(pool)


def _plan_for(run):
    from gradellm.evaluation.graph import GraphBuilder

    return GraphBuilder(
        assets=list(run.submission.assets.all()),
        criteria=list(run.rubric.criteria.prefetch_related("checks")),
        options=dict(run.options or {}),
        stages=run.rubric.metadata.get("grading_stages"),
    ).build()


__all__ = [
    "DEFAULT_POOL",
    "POOL_QUEUE",
    "pool_for_plan",
    "pool_for_workers",
    "queue_for_pool",
    "queue_for_run",
]
