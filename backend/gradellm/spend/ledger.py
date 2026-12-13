from __future__ import annotations

from decimal import Decimal

import structlog
from django.db import transaction

from gradellm.observability import metrics
from gradellm.spend import aggregates, enforcement
from gradellm.spend.aggregates import Totals
from gradellm.spend.models import CallOutcome, SpendRecord

logger = structlog.get_logger(__name__)


@transaction.atomic
def record_call(
    *,
    tenant,
    virtual_key=None,
    run=None,
    judge: str = "",
    model_group: str = "",
    model: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_usd: Decimal | float | str = 0,
    latency_ms: int = 0,
    outcome: str = CallOutcome.OK,
    refusal_code: str = "",
    at=None,
) -> SpendRecord:
    cost = Decimal(str(cost_usd or 0))
    record = SpendRecord.objects.create(
        tenant=tenant,
        virtual_key=virtual_key,
        run=run,
        judge=judge,
        model_group=model_group,
        model=model,
        prompt_tokens=max(0, int(prompt_tokens or 0)),
        completion_tokens=max(0, int(completion_tokens or 0)),
        cost_usd=cost,
        latency_ms=max(0, int(latency_ms or 0)),
        outcome=outcome,
        refusal_code=refusal_code,
        **({"created_at": at} if at is not None else {}),
    )

    totals = Totals(
        cost_usd=cost,
        calls=1,
        prompt_tokens=record.prompt_tokens,
        completion_tokens=record.completion_tokens,
    )
    for key in aggregates.counter_keys(
        tenant_id=tenant.id,
        virtual_key=virtual_key,
        model_group=model_group,
        at=record.created_at,
    ):
        aggregates.bump(key, totals)

    _publish(record)
    return record


def _publish(record: SpendRecord) -> None:
    group = record.model_group or "unattributed"
    metrics.spend_calls.labels(model_group=group, outcome=record.outcome).inc()
    if record.outcome == CallOutcome.REFUSED:
        metrics.limit_rejections.labels(reason=record.refusal_code or "unknown").inc()
        return

    metrics.spend_usd.labels(model_group=group).inc(float(record.cost_usd))
    metrics.spend_tokens.labels(model_group=group, direction="prompt").inc(record.prompt_tokens)
    metrics.spend_tokens.labels(model_group=group, direction="completion").inc(
        record.completion_tokens
    )


def record_refusal(
    *, tenant, virtual_key, decision, judge: str = "", model_group: str = "", run=None
) -> SpendRecord:
    return record_call(
        tenant=tenant,
        virtual_key=virtual_key,
        run=run,
        judge=judge,
        model_group=model_group,
        outcome=CallOutcome.REFUSED,
        refusal_code=decision.code,
    )


def record_verdict(
    *,
    tenant,
    virtual_key,
    run,
    judge_name: str,
    model_group: str,
    verdict,
    latency_s: float,
    outcome: str = CallOutcome.OK,
    rates=None,
) -> SpendRecord:
    prompt = int(getattr(verdict, "prompt_tokens", 0) or 0)
    completion = int(getattr(verdict, "completion_tokens", 0) or 0)
    total = int(getattr(verdict, "tokens_used", 0) or 0)
    if not prompt and not completion and total:
        prompt = total

    record = record_call(
        tenant=tenant,
        virtual_key=virtual_key,
        run=run,
        judge=judge_name,
        model_group=model_group,
        model=getattr(verdict, "model", "") or "",
        prompt_tokens=prompt,
        completion_tokens=completion,
        cost_usd=getattr(verdict, "cost_usd", 0) or 0,
        latency_ms=int(latency_s * 1000),
        outcome=outcome,
    )
    enforcement.record_tokens(
        tenant=tenant,
        virtual_key=virtual_key,
        model_group=model_group,
        tokens=total or record.total_tokens,
        rates=rates,
    )
    return record
