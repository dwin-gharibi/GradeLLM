from __future__ import annotations

import time
from dataclasses import dataclass
from decimal import Decimal

import structlog
from django.conf import settings
from django.core.cache import cache
from django.db.models import Sum
from django.utils import timezone
from rest_framework.throttling import BaseThrottle

logger = structlog.get_logger(__name__)

DEFAULT_LIMITS: dict[str, int] = {
    "submissions_per_minute": 2000,
    "runs_per_minute": 2000,
    "requests_per_minute": 60_000,
}

DEFAULT_DAILY_BUDGET_USD: float | None = None


@dataclass(slots=True)
class QuotaDecision:
    allowed: bool
    reason: str = ""
    retry_after: int | None = None
    spent_usd: float | None = None
    budget_usd: float | None = None

    @property
    def budget_share(self) -> float | None:
        if self.budget_usd is None or self.spent_usd is None or self.budget_usd <= 0:
            return None
        return self.spent_usd / self.budget_usd


def limits_for(tenant) -> dict[str, int]:
    configured = (getattr(tenant, "settings", None) or {}).get("limits") or {}
    return {**DEFAULT_LIMITS, **{k: int(v) for k, v in configured.items()}}


def daily_budget_for(tenant) -> float | None:
    tenant_settings = getattr(tenant, "settings", None) or {}
    if "daily_budget_usd" in tenant_settings:
        value = tenant_settings["daily_budget_usd"]
        return None if value is None else float(value)
    return settings.GRADELLM.get("TENANT_DAILY_BUDGET_USD", DEFAULT_DAILY_BUDGET_USD)


def check_rate(tenant, action: str, *, cost: int = 1) -> QuotaDecision:
    limit = limits_for(tenant).get(f"{action}_per_minute")
    if not limit:
        return QuotaDecision(allowed=True)

    window = int(time.time() // 60)
    key = f"quota:{tenant.id}:{action}:{window}"

    try:
        cache.add(key, 0, timeout=120)
        used = cache.incr(key, cost)
    except Exception:
        logger.warning("quota.cache_unavailable", tenant=tenant.slug, action=action)
        return QuotaDecision(allowed=True)

    if used > limit:
        retry_after = 60 - int(time.time() % 60)
        return QuotaDecision(
            allowed=False,
            reason=f"{action.replace('_', ' ')} limit of {limit}/minute reached",
            retry_after=retry_after,
        )
    return QuotaDecision(allowed=True)


def spend_today(tenant) -> Decimal:
    from gradellm.evaluation.models import EvaluationRun

    start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    total = EvaluationRun.objects.filter(tenant=tenant, created_at__gte=start).aggregate(
        spent=Sum("total_cost_usd")
    )["spent"]
    return Decimal(total or 0)


def estimate_run_cost(tenant, *, fallback: float = 0.0) -> float:
    from gradellm.core.enums import RunStatus
    from gradellm.evaluation.models import EvaluationRun

    recent = (
        EvaluationRun.objects.filter(tenant=tenant, status=RunStatus.COMPLETED)
        .order_by("-created_at")
        .values_list("total_cost_usd", flat=True)[:20]
    )
    costs = [float(value) for value in recent if value is not None]
    if not costs:
        return fallback
    return sum(costs) / len(costs)


def check_budget(tenant, *, estimated_usd: float | None = None) -> QuotaDecision:
    budget = daily_budget_for(tenant)
    if budget is None:
        return QuotaDecision(allowed=True)

    spent = float(spend_today(tenant))
    if spent >= budget:
        return QuotaDecision(
            allowed=False,
            reason=(
                f"this tenant has spent ${spent:.2f} of its ${budget:.2f} daily model "
                "budget; the run was held rather than graded on cheaper evidence"
            ),
            spent_usd=spent,
            budget_usd=budget,
        )

    if estimated_usd is None:
        estimated_usd = estimate_run_cost(
            tenant, fallback=float(settings.GRADELLM.get("RUN_BUDGET_USD") or 0.0)
        )
    if spent + estimated_usd <= budget:
        return QuotaDecision(allowed=True, spent_usd=spent, budget_usd=budget)

    return QuotaDecision(
        allowed=False,
        reason=(
            f"this run is estimated at ${estimated_usd:.2f} and this tenant has "
            f"${budget - spent:.2f} left of its ${budget:.2f} daily model budget; "
            "the run was held rather than graded on cheaper evidence"
        ),
        spent_usd=spent,
        budget_usd=budget,
    )


class TenantRateThrottle(BaseThrottle):
    action = "requests"

    def allow_request(self, request, view) -> bool:
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return True

        decision = check_rate(tenant, self.action)
        if not decision.allowed:
            self._retry_after = decision.retry_after
            logger.info("quota.throttled", tenant=tenant.slug, action=self.action)
            return False
        return True

    def wait(self) -> float | None:
        return getattr(self, "_retry_after", None)


class WriteRateThrottle(TenantRateThrottle):
    unsafe_methods = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    def allow_request(self, request, view) -> bool:
        if request.method not in self.unsafe_methods:
            return True
        return super().allow_request(request, view)


class SubmissionRateThrottle(WriteRateThrottle):
    action = "submissions"


class RunRateThrottle(WriteRateThrottle):
    action = "runs"
