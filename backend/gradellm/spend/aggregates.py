from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

import structlog
from django.db import IntegrityError, transaction
from django.db.models import Count, F, Sum
from django.utils import timezone

from gradellm.spend.models import CounterScope, SpendCounter, SpendRecord
from gradellm.spend.windows import BudgetWindow, window_bounds, window_start

logger = structlog.get_logger(__name__)

ZERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class Totals:
    cost_usd: Decimal = ZERO
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class CounterKey:
    tenant_id: str
    scope: str
    subject: str
    window: str
    window_start: dt.datetime


def counter_keys(
    *, tenant_id: str, virtual_key=None, model_group: str = "", at=None
) -> list[CounterKey]:
    keys: list[CounterKey] = []

    if virtual_key is not None:
        window = virtual_key.budget_window or BudgetWindow.DAY
        keys.append(
            CounterKey(
                tenant_id=str(tenant_id),
                scope=CounterScope.KEY,
                subject=str(virtual_key.id),
                window=window,
                window_start=window_start(window, at),
            )
        )

    for window in (BudgetWindow.DAY, BudgetWindow.MONTH):
        keys.append(
            CounterKey(
                tenant_id=str(tenant_id),
                scope=CounterScope.TENANT,
                subject=str(tenant_id),
                window=window,
                window_start=window_start(window, at),
            )
        )

    if model_group:
        keys.append(
            CounterKey(
                tenant_id=str(tenant_id),
                scope=CounterScope.MODEL_GROUP,
                subject=model_group,
                window=BudgetWindow.DAY,
                window_start=window_start(BudgetWindow.DAY, at),
            )
        )

    return keys


def bump(key: CounterKey, totals: Totals) -> None:
    lookup = {
        "tenant_id": key.tenant_id,
        "scope": key.scope,
        "subject": key.subject,
        "window": key.window,
        "window_start": key.window_start,
    }
    if _apply(lookup, totals):
        return

    try:
        with transaction.atomic():
            SpendCounter.objects.create(
                **lookup,
                cost_usd=totals.cost_usd,
                calls=totals.calls,
                prompt_tokens=totals.prompt_tokens,
                completion_tokens=totals.completion_tokens,
            )
    except IntegrityError:
        _apply(lookup, totals)


def _apply(lookup: dict, totals: Totals) -> int:
    return SpendCounter.objects.filter(**lookup).update(
        cost_usd=F("cost_usd") + totals.cost_usd,
        calls=F("calls") + totals.calls,
        prompt_tokens=F("prompt_tokens") + totals.prompt_tokens,
        completion_tokens=F("completion_tokens") + totals.completion_tokens,
        updated_at=timezone.now(),
    )


def rolling(*, tenant, scope: str, subject: str, window: str, at=None) -> Totals:
    row = SpendCounter.objects.filter(
        tenant=tenant,
        scope=scope,
        subject=str(subject),
        window=window,
        window_start=window_start(window, at),
    ).first()
    if row is None:
        return Totals()
    return Totals(
        cost_usd=row.cost_usd,
        calls=row.calls,
        prompt_tokens=row.prompt_tokens,
        completion_tokens=row.completion_tokens,
    )


def key_spend(virtual_key, *, at=None) -> Totals:
    return rolling(
        tenant=virtual_key.tenant,
        scope=CounterScope.KEY,
        subject=str(virtual_key.id),
        window=virtual_key.budget_window or BudgetWindow.DAY,
        at=at,
    )


def tenant_spend(tenant, *, window: str = BudgetWindow.DAY, at=None) -> Totals:
    return rolling(
        tenant=tenant, scope=CounterScope.TENANT, subject=str(tenant.id), window=window, at=at
    )


def ledger_totals(queryset) -> Totals:
    row = queryset.aggregate(
        cost=Sum("cost_usd"),
        calls=Count("id"),
        prompt=Sum("prompt_tokens"),
        completion=Sum("completion_tokens"),
    )
    return Totals(
        cost_usd=Decimal(row["cost"] or 0),
        calls=int(row["calls"] or 0),
        prompt_tokens=int(row["prompt"] or 0),
        completion_tokens=int(row["completion"] or 0),
    )


def ledger_window(scope: str, subject: str, *, tenant, window: str, at=None):
    start, end = window_bounds(window, at)
    rows = SpendRecord.objects.filter(created_at__gte=start, created_at__lt=end)

    if scope == CounterScope.KEY:
        return rows.filter(virtual_key_id=subject)
    if scope == CounterScope.TENANT:
        return rows.filter(tenant_id=subject)
    if scope == CounterScope.MODEL_GROUP:
        return rows.filter(tenant=tenant, model_group=subject)
    raise ValueError(f"unknown counter scope: {scope!r}")


def seed_counter(*, tenant, scope: str, subject: str, window: str, at=None) -> Totals:
    totals = ledger_totals(ledger_window(scope, subject, tenant=tenant, window=window, at=at))
    start = window_start(window, at)
    lookup = {
        "tenant_id": str(tenant.id),
        "scope": scope,
        "subject": str(subject),
        "window": window,
        "window_start": start,
    }
    defaults = {
        "cost_usd": totals.cost_usd,
        "calls": totals.calls,
        "prompt_tokens": totals.prompt_tokens,
        "completion_tokens": totals.completion_tokens,
        "reconciled_at": timezone.now(),
    }
    SpendCounter.objects.update_or_create(**lookup, defaults=defaults)
    return totals
