from __future__ import annotations

from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

import structlog
from django.db import transaction
from rest_framework.exceptions import ValidationError

from gradellm.actions import serializers as action_serializers
from gradellm.actions.base import ActionRefused
from gradellm.actions.lifecycle import cancel, requeue
from gradellm.actions.rejudge import rejudge
from gradellm.actions.review import hold, override, release
from gradellm.evaluation.models import EvaluationRun
from gradellm.tenancy import quotas
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)

MAX_BATCH_SIZE = 100

SPENDING_ACTIONS = frozenset({"requeue", "rejudge"})


@dataclass(slots=True)
class BulkOutcome:
    run_id: str
    ok: bool
    status: str
    detail: str = ""
    run: EvaluationRun | None = None


def bulk_apply(
    *,
    tenant,
    actor,
    action: str,
    run_ids: list[Any],
    params: dict | None = None,
) -> list[BulkOutcome]:
    name = (action or "").strip()
    handler = _HANDLERS.get(name)
    if handler is None:
        raise ActionRefused(
            f"'{name or action}' is not a bulk action. Available: "
            f"{', '.join(sorted(_HANDLERS))}.",
            status_code=400,
        )

    ids: list[str] = []
    for raw in run_ids or []:
        value = str(raw)
        if value not in ids:
            ids.append(value)

    if not ids:
        raise ActionRefused("Name at least one run.", status_code=400)
    if len(ids) > MAX_BATCH_SIZE:
        raise ActionRefused(
            f"{len(ids)} runs is more than one request should carry; the limit is "
            f"{MAX_BATCH_SIZE}. Split the batch.",
            status_code=400,
        )

    validated = _validate_params(name, params or {})

    if name in SPENDING_ACTIONS:
        rate = quotas.check_rate(tenant, "runs", cost=len(ids))
        if not rate.allowed:
            raise ActionRefused(rate.reason, status_code=429)
        budget = quotas.check_budget(tenant)
        if not budget.allowed:
            raise ActionRefused(budget.reason, status_code=429)

    found = {
        str(run.id): run
        for run in EvaluationRun.objects.filter(tenant=tenant, id__in=ids).select_related(
            "tenant", "rubric", "submission__assignment", "grade"
        )
    }
    if not found:
        raise ActionRefused("None of the requested runs exist in this tenant.", status_code=404)

    outcomes: list[BulkOutcome] = []
    for run_id in ids:
        run = found.get(run_id)
        if run is None:
            outcomes.append(
                BulkOutcome(run_id, False, "not_found", "no such run in this tenant")
            )
            continue
        outcomes.append(_apply_one(handler, run_id, run, actor, validated))

    applied = sum(1 for outcome in outcomes if outcome.ok)
    record_audit(
        tenant=tenant,
        action="run.bulk_action",
        actor=actor,
        payload={
            "action": name,
            "requested": len(ids),
            "applied": applied,
            "failed": len(outcomes) - applied,
            "run_ids": ids,
        },
    )
    logger.info("run.bulk_action", action=name, requested=len(ids), applied=applied)
    return outcomes


def _apply_one(handler, run_id: str, run, actor, params: dict) -> BulkOutcome:
    try:
        scope = nullcontext() if handler is _rejudge else transaction.atomic()
        with scope:
            updated = handler(run, actor, params)
    except ActionRefused as exc:
        return BulkOutcome(run_id, False, "refused", exc.detail)
    except Exception as exc:
        logger.exception("run.bulk_action_failed", run_id=run_id)
        return BulkOutcome(run_id, False, "error", f"{type(exc).__name__}: {exc}")
    return BulkOutcome(run_id, True, "applied", run=updated)


def _requeue(run, actor, params):
    return requeue(
        run=run,
        actor=actor,
        bust_cache=params.get("bust_cache", False),
        reason=params.get("reason", ""),
    )


def _rejudge(run, actor, params):
    return rejudge(
        run=run,
        actor=actor,
        judges=params["judges"],
        criteria=params.get("criteria"),
        stance=params.get("stance"),
        reason=params.get("reason", ""),
    ).run


def _cancel(run, actor, params):
    return cancel(run=run, actor=actor, reason=params.get("reason", "")).run


def _release(run, actor, params):
    release(run=run, actor=actor, reason=params["reason"])
    run.refresh_from_db()
    return run


def _hold(run, actor, params):
    hold(run=run, actor=actor, reason=params["reason"])
    run.refresh_from_db()
    return run


def _override(run, actor, params):
    override(
        run=run,
        actor=actor,
        criterion_key=params["criterion"],
        points=params["points"],
        reason=params["reason"],
        use_for_calibration=params.get("use_for_calibration", True),
    )
    run.refresh_from_db()
    return run


_HANDLERS = {
    "requeue": _requeue,
    "rejudge": _rejudge,
    "cancel": _cancel,
    "release": _release,
    "hold": _hold,
    "override": _override,
}

_PARAM_SERIALIZERS = {
    "requeue": action_serializers.RequeueSerializer,
    "rejudge": action_serializers.RejudgeSerializer,
    "cancel": action_serializers.CancelSerializer,
    "release": action_serializers.ReasonSerializer,
    "hold": action_serializers.ReasonSerializer,
    "override": action_serializers.OverrideSerializer,
}


def _validate_params(action: str, params: dict) -> dict:
    serializer = _PARAM_SERIALIZERS[action](data=params)
    try:
        serializer.is_valid(raise_exception=True)
    except ValidationError as exc:
        raise ActionRefused(
            f"the params for '{action}' are not valid: {exc.detail}", status_code=400
        ) from exc
    return dict(serializer.validated_data)
