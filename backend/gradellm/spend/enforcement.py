from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import structlog
from django.conf import settings

from gradellm.spend import aggregates
from gradellm.spend.limits import RateLimiter, limiter
from gradellm.spend.models import CounterScope
from gradellm.spend.windows import BudgetWindow, window_end

logger = structlog.get_logger(__name__)

CODE_KEY_DISABLED = "key_disabled"
CODE_KEY_EXPIRED = "key_expired"
CODE_MODEL_NOT_ALLOWED = "model_not_allowed"
CODE_KEY_BUDGET = "key_budget_exhausted"
CODE_TENANT_BUDGET = "tenant_budget_exhausted"
CODE_TENANT_TOKENS = "tenant_token_budget_exhausted"
CODE_KEY_RPM = "key_rpm_exceeded"
CODE_KEY_TPM = "key_tpm_exceeded"
CODE_TENANT_RPM = "tenant_rpm_exceeded"
CODE_TENANT_TPM = "tenant_tpm_exceeded"
CODE_MODEL_RPM = "model_group_rpm_exceeded"
CODE_MODEL_TPM = "model_group_tpm_exceeded"

WINDOW_NOUNS = {
    BudgetWindow.DAY: "daily",
    BudgetWindow.WEEK: "weekly",
    BudgetWindow.MONTH: "monthly",
    BudgetWindow.TOTAL: "lifetime",
}


@dataclass(slots=True)
class SpendDecision:
    allowed: bool
    code: str = ""
    reason: str = ""
    retry_after: int | None = None
    spent_usd: Decimal | None = None
    budget_usd: Decimal | None = None
    degraded: bool = False

    @property
    def budget_share(self) -> float | None:
        if self.budget_usd is None or self.spent_usd is None or self.budget_usd <= 0:
            return None
        return float(self.spent_usd) / float(self.budget_usd)


def _reset_note(window: str, at=None) -> str:
    end = window_end(window, at)
    return f"; it resets at {end:%Y-%m-%d %H:%M UTC}" if end else ""


def _money(value) -> str:
    return f"${Decimal(value):.2f}"


def tenant_model_limits(tenant) -> dict[str, int | None]:
    configured = (getattr(tenant, "settings", None) or {}).get("model_limits") or {}
    defaults = {
        "rpm": settings.GRADELLM.get("TENANT_MODEL_RPM"),
        "tpm": settings.GRADELLM.get("TENANT_MODEL_TPM"),
    }
    return {
        "rpm": _optional_int(configured.get("rpm", defaults["rpm"])),
        "tpm": _optional_int(configured.get("tpm", defaults["tpm"])),
    }


def model_group_limits(model_group: str) -> dict[str, int | None]:
    configured = (settings.GRADELLM.get("MODEL_GROUP_LIMITS") or {}).get(model_group) or {}
    return {
        "rpm": _optional_int(configured.get("rpm")),
        "tpm": _optional_int(configured.get("tpm")),
    }


def _optional_int(value) -> int | None:
    return None if value is None else int(value)


def check_call(
    *,
    tenant,
    virtual_key=None,
    model_group: str = "",
    judge_name: str = "",
    at=None,
    rate_limiter: RateLimiter | None = None,
) -> SpendDecision:
    rates = rate_limiter or limiter()
    budget = _check_budgets(
        tenant=tenant,
        virtual_key=virtual_key,
        model_group=model_group,
        judge_name=judge_name,
        at=at,
    )
    if not budget.allowed:
        return budget

    levels = _levels(tenant=tenant, virtual_key=virtual_key, model_group=model_group)
    tokens = _check_token_rates(levels=levels, rates=rates)
    if not tokens.allowed:
        return tokens

    requests = _reserve_request_slots(levels=levels, rates=rates)
    if not requests.allowed:
        return requests

    return SpendDecision(
        allowed=True,
        spent_usd=budget.spent_usd,
        budget_usd=budget.budget_usd,
        degraded=tokens.degraded or requests.degraded,
    )


def _check_budgets(
    *, tenant, virtual_key, model_group: str, judge_name: str = "", at=None
) -> SpendDecision:
    spent = None

    if virtual_key is not None:
        refusal = _check_eligibility(
            virtual_key, model_group=model_group, judge_name=judge_name
        )
        if refusal is not None:
            return refusal

        if virtual_key.max_budget_usd is not None:
            spent = aggregates.key_spend(virtual_key, at=at).cost_usd
            refusal = _check_key_budget(virtual_key, spent=spent, at=at)
            if refusal is not None:
                return refusal

    refusal = _check_tenant_budget(tenant, at=at)
    if refusal is not None:
        return refusal

    if spent is None:
        return SpendDecision(allowed=True)
    return SpendDecision(allowed=True, spent_usd=spent, budget_usd=virtual_key.max_budget_usd)


def _check_eligibility(
    virtual_key, *, model_group: str, judge_name: str = ""
) -> SpendDecision | None:
    name = virtual_key.name

    if virtual_key.disabled_at is not None:
        return SpendDecision(
            allowed=False,
            code=CODE_KEY_DISABLED,
            reason=(
                f"key '{name}' was disabled on "
                f"{virtual_key.disabled_at:%Y-%m-%d %H:%M UTC} and may not spend; "
                "re-enable it or use another key"
            ),
        )

    api_key = virtual_key.api_key
    if api_key.revoked_at is not None:
        return SpendDecision(
            allowed=False,
            code=CODE_KEY_EXPIRED,
            reason=(
                f"key '{name}' was revoked on {api_key.revoked_at:%Y-%m-%d %H:%M UTC}; "
                "issue a replacement rather than reinstating it"
            ),
        )
    if not api_key.is_active:
        return SpendDecision(
            allowed=False,
            code=CODE_KEY_EXPIRED,
            reason=(
                f"key '{name}' expired on {api_key.expires_at:%Y-%m-%d %H:%M UTC}; "
                "rotate it or move its expires_at forward"
            ),
        )

    if model_group and not virtual_key.allows(model_group):
        from gradellm.spend.catalog import judges_in

        allowed = ", ".join(virtual_key.allowed_model_groups)
        blocked = judges_in(model_group)
        detail = f" ({', '.join(blocked)})" if blocked else ""
        subject = (
            f"judge '{judge_name}' bills to '{model_group}'"
            if judge_name
            else f"'{model_group}'"
        )
        return SpendDecision(
            allowed=False,
            code=CODE_MODEL_NOT_ALLOWED,
            reason=(
                f"key '{name}' may use the model groups {allowed}; "
                f"{subject}{detail}, which is not on its allow-list - add it to "
                "allowed_model_groups or route this run to a key that has it"
            ),
        )
    return None


def _check_key_budget(virtual_key, *, spent, at=None) -> SpendDecision | None:
    name = virtual_key.name
    window = virtual_key.budget_window or BudgetWindow.DAY
    if spent < virtual_key.max_budget_usd:
        return None

    return SpendDecision(
        allowed=False,
        code=CODE_KEY_BUDGET,
        reason=(
            f"this key's {WINDOW_NOUNS[window]} budget of "
            f"{_money(virtual_key.max_budget_usd)} is spent "
            f"({_money(spent)} recorded against key '{name}')"
            f"{_reset_note(window, at)}; raise max_budget_usd to continue sooner"
        ),
        spent_usd=spent,
        budget_usd=virtual_key.max_budget_usd,
    )


def _check_tenant_budget(tenant, *, at=None) -> SpendDecision | None:
    from gradellm.tenancy import quotas

    daily = quotas.daily_budget_for(tenant)
    if daily is not None:
        spent = aggregates.tenant_spend(tenant, window=BudgetWindow.DAY, at=at).cost_usd
        if spent >= Decimal(str(daily)):
            return SpendDecision(
                allowed=False,
                code=CODE_TENANT_BUDGET,
                reason=(
                    f"tenant '{tenant.slug}' has spent {_money(spent)} of its "
                    f"{_money(daily)} daily model budget"
                    f"{_reset_note(BudgetWindow.DAY, at)}"
                ),
                spent_usd=spent,
                budget_usd=Decimal(str(daily)),
            )

    monthly = tenant.monthly_cost_budget_usd
    monthly_tokens = tenant.monthly_token_budget
    if monthly is None and monthly_tokens is None:
        return None

    totals = aggregates.tenant_spend(tenant, window=BudgetWindow.MONTH, at=at)
    if monthly is not None and totals.cost_usd >= monthly:
        return SpendDecision(
            allowed=False,
            code=CODE_TENANT_BUDGET,
            reason=(
                f"tenant '{tenant.slug}' has spent {_money(totals.cost_usd)} of its "
                f"{_money(monthly)} monthly model budget"
                f"{_reset_note(BudgetWindow.MONTH, at)}"
            ),
            spent_usd=totals.cost_usd,
            budget_usd=monthly,
        )

    if monthly_tokens is not None and totals.total_tokens >= monthly_tokens:
        return SpendDecision(
            allowed=False,
            code=CODE_TENANT_TOKENS,
            reason=(
                f"tenant '{tenant.slug}' has used {totals.total_tokens:,} of its "
                f"{monthly_tokens:,} monthly token budget"
                f"{_reset_note(BudgetWindow.MONTH, at)}"
            ),
        )
    return None


@dataclass(frozen=True, slots=True)
class _Level:
    scope: str
    subject: str
    label: str
    rpm: int | None
    tpm: int | None


_CODES = {
    CounterScope.KEY: (CODE_KEY_RPM, CODE_KEY_TPM),
    CounterScope.TENANT: (CODE_TENANT_RPM, CODE_TENANT_TPM),
    CounterScope.MODEL_GROUP: (CODE_MODEL_RPM, CODE_MODEL_TPM),
}


def _levels(*, tenant, virtual_key, model_group: str) -> list[_Level]:
    levels: list[_Level] = []

    if virtual_key is not None:
        levels.append(
            _Level(
                scope=CounterScope.KEY,
                subject=str(virtual_key.id),
                label=f"key '{virtual_key.name}'",
                rpm=virtual_key.rpm_limit,
                tpm=virtual_key.tpm_limit,
            )
        )

    tenant_limits = tenant_model_limits(tenant)
    levels.append(
        _Level(
            scope=CounterScope.TENANT,
            subject=str(tenant.id),
            label=f"tenant '{tenant.slug}'",
            rpm=tenant_limits["rpm"],
            tpm=tenant_limits["tpm"],
        )
    )

    if model_group:
        group_limits = model_group_limits(model_group)
        levels.append(
            _Level(
                scope=CounterScope.MODEL_GROUP,
                subject=model_group,
                label=f"model group '{model_group}'",
                rpm=group_limits["rpm"],
                tpm=group_limits["tpm"],
            )
        )

    return levels


def _check_token_rates(*, levels: list[_Level], rates) -> SpendDecision:
    degraded = False

    for level in levels:
        if not level.tpm:
            continue
        decision = rates.peek(token_key(level.scope, level.subject), limit=level.tpm)
        degraded = degraded or decision.degraded
        if not decision.allowed:
            return SpendDecision(
                allowed=False,
                code=_CODES[level.scope][1],
                reason=(
                    f"{level.label} is limited to {level.tpm:,} tokens/minute and has "
                    f"used {decision.observed:,} in the current window; retry in "
                    f"{decision.retry_after}s or raise the limit"
                ),
                retry_after=decision.retry_after,
            )

    return SpendDecision(allowed=True, degraded=degraded)


def _reserve_request_slots(*, levels: list[_Level], rates) -> SpendDecision:
    degraded = False
    taken: list[str] = []

    for level in levels:
        if not level.rpm:
            continue
        key = request_key(level.scope, level.subject)
        decision = rates.reserve(key, limit=level.rpm, cost=1)
        degraded = degraded or decision.degraded
        if decision.allowed:
            taken.append(key)
            continue

        for spent in taken:
            rates.release(spent, amount=1)
        return SpendDecision(
            allowed=False,
            code=_CODES[level.scope][0],
            reason=(
                f"{level.label} is limited to {level.rpm:,} model calls/minute and has "
                f"made {decision.observed:,} in the current window; retry in "
                f"{decision.retry_after}s or raise the limit"
            ),
            retry_after=decision.retry_after,
        )

    return SpendDecision(allowed=True, degraded=degraded)


def record_tokens(*, tenant, virtual_key, model_group: str, tokens: int, rates=None) -> None:
    if tokens <= 0:
        return

    watched = [
        token_key(level.scope, level.subject)
        for level in _levels(tenant=tenant, virtual_key=virtual_key, model_group=model_group)
        if level.tpm
    ]
    if not watched:
        return

    limiter_ = rates or limiter()
    for key in watched:
        limiter_.record(key, amount=tokens)


def request_key(scope: str, subject) -> str:
    return f"rpm:{scope}:{subject}"


def token_key(scope: str, subject) -> str:
    return f"tpm:{scope}:{subject}"
