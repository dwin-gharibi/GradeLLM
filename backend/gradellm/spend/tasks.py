from __future__ import annotations

from decimal import Decimal

import structlog
from celery import shared_task
from django.db.models import Count, Sum
from django.utils import timezone

from gradellm.observability import metrics
from gradellm.spend.aggregates import Totals
from gradellm.spend.models import CounterScope, SpendCounter, SpendRecord, VirtualKey
from gradellm.spend.windows import ROLLING_WINDOWS, BudgetWindow, window_bounds, window_start

logger = structlog.get_logger(__name__)

ZERO = Decimal("0")

TENANT_WINDOWS = (BudgetWindow.DAY, BudgetWindow.MONTH)
MODEL_GROUP_WINDOWS = (BudgetWindow.DAY,)


@shared_task(name="gradellm.spend.tasks.reconcile_spend_counters")
def reconcile_spend_counters(
    windows: list[str] | None = None, include_total: bool = False, at=None
) -> dict:
    chosen = list(windows or ROLLING_WINDOWS)
    if include_total:
        chosen.append(BudgetWindow.TOTAL)

    checked = 0
    corrected = 0
    drift_total = ZERO

    for window in chosen:
        report = reconcile_window(window, at=at)
        checked += report["checked"]
        corrected += report["corrected"]
        drift_total += report["drift_usd"]

    if corrected:
        logger.warning(
            "spend.counters_corrected",
            windows=chosen,
            checked=checked,
            corrected=corrected,
            drift_usd=str(drift_total),
        )
    return {
        "windows": chosen,
        "checked": checked,
        "corrected": corrected,
        "drift_usd": str(drift_total),
    }


def reconcile_window(window: str, *, at=None) -> dict:
    start, end = window_bounds(window, at)
    period = window_start(window, at)
    checked = 0
    corrected = 0
    drift_total = ZERO

    for tenant_id in _tenants_in_play(window, period, start, end):
        rows = SpendRecord.objects.filter(
            tenant_id=tenant_id, created_at__gte=start, created_at__lt=end
        )
        for scope, subject, truth in _truth_for(tenant_id, window, rows):
            checked += 1
            drift = _correct(
                tenant_id=tenant_id,
                scope=scope,
                subject=subject,
                window=window,
                period=period,
                truth=truth,
            )
            if drift is not None:
                corrected += 1
                drift_total += abs(drift)
                metrics.spend_counter_drift.inc(float(abs(drift)))

    return {"checked": checked, "corrected": corrected, "drift_usd": drift_total}


def _tenants_in_play(window: str, period, start, end) -> set:
    from_counters = set(
        SpendCounter.objects.filter(window=window, window_start=period)
        .values_list("tenant_id", flat=True)
        .distinct()
    )
    from_ledger = set(
        SpendRecord.objects.filter(created_at__gte=start, created_at__lt=end)
        .values_list("tenant_id", flat=True)
        .distinct()
    )
    return from_counters | from_ledger


def _truth_for(tenant_id, window: str, rows):
    if window in TENANT_WINDOWS:
        yield CounterScope.TENANT, str(tenant_id), _aggregate(rows)

    if window in MODEL_GROUP_WINDOWS:
        for row in rows.exclude(model_group="").values("model_group").annotate(**_ANNOTATIONS):
            yield CounterScope.MODEL_GROUP, row["model_group"], _totals(row)

    key_ids = set(
        VirtualKey.objects.filter(tenant_id=tenant_id, budget_window=window).values_list(
            "id", flat=True
        )
    )
    if not key_ids:
        return
    seen = set()
    for row in (
        rows.filter(virtual_key_id__in=key_ids)
        .values("virtual_key_id")
        .annotate(**_ANNOTATIONS)
    ):
        seen.add(row["virtual_key_id"])
        yield CounterScope.KEY, str(row["virtual_key_id"]), _totals(row)

    for key_id in key_ids - seen:
        yield CounterScope.KEY, str(key_id), Totals()


_ANNOTATIONS = {
    "cost": Sum("cost_usd"),
    "calls": Count("id"),
    "prompt": Sum("prompt_tokens"),
    "completion": Sum("completion_tokens"),
}


def _aggregate(rows) -> Totals:
    return _totals(rows.aggregate(**_ANNOTATIONS))


def _totals(row: dict) -> Totals:
    return Totals(
        cost_usd=Decimal(row.get("cost") or 0),
        calls=int(row.get("calls") or 0),
        prompt_tokens=int(row.get("prompt") or 0),
        completion_tokens=int(row.get("completion") or 0),
    )


def _correct(*, tenant_id, scope, subject, window, period, truth) -> Decimal | None:
    counter = SpendCounter.objects.filter(
        tenant_id=tenant_id,
        scope=scope,
        subject=subject,
        window=window,
        window_start=period,
    ).first()

    if counter is None:
        if not truth.calls:
            return None
        SpendCounter.objects.create(
            tenant_id=tenant_id,
            scope=scope,
            subject=subject,
            window=window,
            window_start=period,
            cost_usd=truth.cost_usd,
            calls=truth.calls,
            prompt_tokens=truth.prompt_tokens,
            completion_tokens=truth.completion_tokens,
            reconciled_at=timezone.now(),
            last_drift_usd=truth.cost_usd,
        )
        return truth.cost_usd

    drift = truth.cost_usd - counter.cost_usd
    in_step = (
        drift == ZERO
        and counter.calls == truth.calls
        and counter.prompt_tokens == truth.prompt_tokens
        and counter.completion_tokens == truth.completion_tokens
    )
    if in_step:
        SpendCounter.objects.filter(pk=counter.pk).update(reconciled_at=timezone.now())
        return None

    SpendCounter.objects.filter(pk=counter.pk).update(
        cost_usd=truth.cost_usd,
        calls=truth.calls,
        prompt_tokens=truth.prompt_tokens,
        completion_tokens=truth.completion_tokens,
        reconciled_at=timezone.now(),
        last_drift_usd=drift,
        updated_at=timezone.now(),
    )
    return drift


__all__ = ["reconcile_spend_counters", "reconcile_window"]
