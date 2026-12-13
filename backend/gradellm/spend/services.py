from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import structlog
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from gradellm.spend import aggregates, catalog
from gradellm.spend.models import (
    CallOutcome,
    CounterScope,
    RunAttribution,
    SpendRecord,
    VirtualKey,
)
from gradellm.spend.windows import BudgetWindow, elapsed_share, window_bounds
from gradellm.tenancy.services import issue_api_key, record_audit, rotate_api_key

logger = structlog.get_logger(__name__)

YOUNG_WINDOW_SHARE = 0.1
MIN_SAMPLE_CALLS = 20

TOO_EARLY = "too early to say"

USD_SCALE = Decimal("0.000001")


def usd(value) -> str:
    return str(Decimal(value or 0).quantize(USD_SCALE))


@dataclass(slots=True)
class IssuedKey:
    virtual_key: VirtualKey
    secret: str


def validate_model_groups(groups) -> list[str]:
    if groups in (None, ""):
        return []
    if not isinstance(groups, list | tuple):
        raise ValidationError({"allowed_model_groups": "must be a list of model group names"})

    wanted = [str(item).strip() for item in groups if str(item).strip()]
    known = set(catalog.known_groups())
    unknown = sorted({name for name in wanted if name not in known})
    if unknown:
        raise ValidationError(
            {
                "allowed_model_groups": (
                    f"unknown model group(s): {', '.join(unknown)}. "
                    f"Known groups: {', '.join(sorted(known))}"
                )
            }
        )
    return list(dict.fromkeys(wanted))


@transaction.atomic
def create_virtual_key(
    *,
    tenant,
    name: str,
    scopes: list[str] | None = None,
    expires_at=None,
    actor=None,
    **policy,
) -> IssuedKey:
    api_key, secret = issue_api_key(
        tenant=tenant, name=name, scopes=scopes, expires_at=expires_at
    )
    virtual_key = VirtualKey.objects.create(
        tenant=tenant,
        api_key=api_key,
        allowed_model_groups=validate_model_groups(policy.pop("allowed_model_groups", None)),
        **policy,
    )
    record_audit(
        tenant=tenant,
        action="spend.key_issued",
        actor=actor,
        target=virtual_key,
        payload={
            "name": name,
            "prefix": api_key.prefix,
            "budget_usd": str(virtual_key.max_budget_usd or ""),
            "window": virtual_key.budget_window,
            "model_groups": virtual_key.allowed_model_groups,
        },
    )
    logger.info("spend.key_issued", tenant=tenant.slug, key=name, prefix=api_key.prefix)
    return IssuedKey(virtual_key=virtual_key, secret=secret)


@transaction.atomic
def update_virtual_key(virtual_key: VirtualKey, *, actor=None, **changes) -> VirtualKey:
    if "allowed_model_groups" in changes:
        changes["allowed_model_groups"] = validate_model_groups(changes["allowed_model_groups"])

    expires_at = changes.pop("expires_at", ...)
    if expires_at is not ...:
        virtual_key.api_key.expires_at = expires_at
        virtual_key.api_key.save(update_fields=["expires_at", "updated_at"])

    previous_window = virtual_key.budget_window
    for field, value in changes.items():
        setattr(virtual_key, field, value)
    virtual_key.save()

    if virtual_key.budget_window != previous_window:
        aggregates.seed_counter(
            tenant=virtual_key.tenant,
            scope=CounterScope.KEY,
            subject=str(virtual_key.id),
            window=virtual_key.budget_window,
        )

    record_audit(
        tenant=virtual_key.tenant,
        action="spend.key_updated",
        actor=actor,
        target=virtual_key,
        payload={"changed": sorted(changes), "expiry_changed": expires_at is not ...},
    )
    return virtual_key


@transaction.atomic
def rotate_virtual_key(virtual_key: VirtualKey, *, actor=None) -> IssuedKey:
    secret = rotate_api_key(virtual_key.api_key)
    record_audit(
        tenant=virtual_key.tenant,
        action="spend.key_rotated",
        actor=actor,
        target=virtual_key,
        payload={"prefix": virtual_key.api_key.prefix},
    )
    logger.info("spend.key_rotated", tenant=virtual_key.tenant.slug, key=virtual_key.name)
    return IssuedKey(virtual_key=virtual_key, secret=secret)


@transaction.atomic
def revoke_virtual_key(virtual_key: VirtualKey, *, actor=None) -> None:
    virtual_key.api_key.revoked_at = timezone.now()
    virtual_key.api_key.save(update_fields=["revoked_at", "updated_at"])
    virtual_key.disabled_at = timezone.now()
    virtual_key.save(update_fields=["disabled_at", "updated_at"])
    record_audit(
        tenant=virtual_key.tenant,
        action="spend.key_revoked",
        actor=actor,
        target=virtual_key,
        payload={"prefix": virtual_key.api_key.prefix},
    )


def attribute_run(run, api_key) -> RunAttribution | None:
    if api_key is None:
        return None
    virtual_key = VirtualKey.objects.filter(api_key=api_key).first()
    if virtual_key is None:
        return None
    attribution, _ = RunAttribution.objects.get_or_create(run=run, virtual_key=virtual_key)
    return attribution


def ledger_for(tenant, *, window: str = BudgetWindow.DAY, at=None):
    start, end = window_bounds(window, at)
    return SpendRecord.objects.filter(tenant=tenant, created_at__gte=start, created_at__lt=end)


def summary(tenant, *, window: str = BudgetWindow.DAY, at=None) -> dict:
    rows = ledger_for(tenant, window=window, at=at)
    billable = rows.exclude(outcome=CallOutcome.REFUSED)
    start, end = window_bounds(window, at)

    by_key = [
        {
            "key_id": str(row["virtual_key"]) if row["virtual_key"] else None,
            "key_name": row["virtual_key__api_key__name"] or "unattributed",
            "team": row["virtual_key__team"] or "",
            "cost_usd": usd(row["cost"]),
            "calls": row["calls"],
            "tokens": (row["prompt"] or 0) + (row["completion"] or 0),
        }
        for row in _grouped(
            billable, "virtual_key", "virtual_key__api_key__name", "virtual_key__team"
        )
    ]
    by_model_group = [
        {
            "model_group": row["model_group"] or "unattributed",
            "cost_usd": usd(row["cost"]),
            "calls": row["calls"],
            "tokens": (row["prompt"] or 0) + (row["completion"] or 0),
        }
        for row in _grouped(billable, "model_group")
    ]
    by_judge = [
        {
            "judge": row["judge"] or "unattributed",
            "cost_usd": usd(row["cost"]),
            "calls": row["calls"],
            "tokens": (row["prompt"] or 0) + (row["completion"] or 0),
        }
        for row in _grouped(billable, "judge")
    ]

    totals = aggregates.ledger_totals(billable)
    refusals = list(
        rows.filter(outcome=CallOutcome.REFUSED)
        .values("refusal_code")
        .annotate(calls=Count("id"))
        .order_by("-calls")
    )

    return {
        "window": window,
        "window_start": start,
        "window_end": end,
        "total_usd": usd(totals.cost_usd),
        "total_calls": totals.calls,
        "total_tokens": totals.total_tokens,
        "by_key": by_key,
        "by_model_group": by_model_group,
        "by_judge": by_judge,
        "refusals": [
            {"reason": row["refusal_code"] or "unknown", "calls": row["calls"]}
            for row in refusals
        ],
    }


def _grouped(queryset, *fields):
    return (
        queryset.values(*fields)
        .annotate(
            cost=Sum("cost_usd"),
            calls=Count("id"),
            prompt=Sum("prompt_tokens"),
            completion=Sum("completion_tokens"),
        )
        .order_by("-cost")
    )


def forecast(tenant, *, window: str = BudgetWindow.DAY, at=None) -> dict:
    totals = aggregates.ledger_totals(
        ledger_for(tenant, window=window, at=at).exclude(outcome=CallOutcome.REFUSED)
    )
    start, end = window_bounds(window, at)
    share = elapsed_share(window, at)
    spent = totals.cost_usd

    if window == BudgetWindow.TOTAL:
        return {
            "window": window,
            "window_start": start,
            "window_end": end,
            "elapsed_share": 1.0,
            "spent_usd": usd(spent),
            "calls": totals.calls,
            "projected_usd": usd(spent),
            "reliable": False,
            "basis": (
                "a lifetime budget has no window to extrapolate over, so this is "
                "spend to date rather than a projection"
            ),
        }

    if share <= 0:
        projected = spent
    else:
        projected = (spent / Decimal(str(share))).quantize(Decimal("0.000001"))

    young = share < YOUNG_WINDOW_SHARE
    thin = totals.calls < MIN_SAMPLE_CALLS
    reliable = not (young or thin)

    if reliable:
        basis = (
            f"{share:.0%} of this {window} has elapsed and {totals.calls} calls have been "
            f"recorded; the projection assumes the rest of the window looks like the part "
            f"that has run"
        )
    else:
        reasons = []
        if young:
            reasons.append(
                f"only {share:.0%} of this {window} has elapsed, so the projection "
                f"multiplies what has happened by {1 / share:.0f}"
                if share > 0
                else f"this {window} has only just begun"
            )
        if thin:
            reasons.append(f"{totals.calls} call(s) is too small a sample to extrapolate from")
        basis = f"{TOO_EARLY}: " + "; ".join(reasons)

    return {
        "window": window,
        "window_start": start,
        "window_end": end,
        "elapsed_share": round(share, 4),
        "spent_usd": usd(spent),
        "calls": totals.calls,
        "projected_usd": usd(projected),
        "reliable": reliable,
        "basis": basis,
    }
