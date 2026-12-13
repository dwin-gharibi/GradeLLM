from __future__ import annotations

import math
import time
from collections.abc import Callable

from gradellm.core.exceptions import TransientError
from gradellm.guardrails.base import (
    GuardrailBlocked,
    GuardrailContext,
    ModelResponse,
    run_post_call,
    run_pre_call,
)
from gradellm.llmcache.base import ModelCall, ModelCompletion
from gradellm.llmcache.store import ResponseCache
from gradellm.observability.callbacks import (
    BLOCKED,
    CACHE_HIT,
    ERROR,
    OK,
    UNAVAILABLE,
    ModelCallEvent,
    emit,
)


def complete(
    call: ModelCall,
    invoke: Callable[[], ModelCompletion],
    *,
    cache: ResponseCache | None = None,
) -> ModelCompletion:
    store = cache if cache is not None else ResponseCache()
    context = GuardrailContext(
        tenant_slug=call.tenant_slug,
        run_id=call.run_id,
        criterion_key=call.criterion_key,
        judge=call.provider,
        model=call.model,
    )

    started = time.perf_counter()
    cached = store.get(call)
    if cached is not None and _worth_storing(call, cached):
        emit(
            ModelCallEvent(
                call=call,
                outcome=CACHE_HIT,
                latency_ms=_elapsed_ms(started),
                completion=cached,
                guardrails=list(cached.guardrails),
            )
        )
        return cached

    try:
        completion = invoke()
    except Exception as exc:
        emit(
            ModelCallEvent(
                call=call,
                outcome=UNAVAILABLE if isinstance(exc, TransientError) else ERROR,
                latency_ms=_elapsed_ms(started),
                error=f"{type(exc).__name__}: {exc}"[:500],
            )
        )
        raise

    completion.latency_ms = _elapsed_ms(started)
    report = run_post_call(
        ModelResponse(
            text=completion.text,
            parsed=completion.parsed,
            schema=call.response_schema,
            finish_reason=completion.finish_reason,
        ),
        context,
    )
    completion.guardrails = [finding.as_dict() for finding in report.findings]

    blocking = report.blocking
    if blocking is not None:
        emit(
            ModelCallEvent(
                call=call,
                outcome=BLOCKED,
                latency_ms=completion.latency_ms,
                completion=completion,
                error=blocking.summary[:500],
                guardrails=completion.guardrails,
            )
        )
        raise GuardrailBlocked(blocking)

    if _worth_storing(call, completion):
        store.set(call, completion)

    emit(
        ModelCallEvent(
            call=call,
            outcome=OK,
            latency_ms=completion.latency_ms,
            completion=completion,
            guardrails=completion.guardrails,
        )
    )
    return completion


def _worth_storing(call: ModelCall, completion: ModelCompletion) -> bool:
    if call.response_schema is None:
        return True
    if completion.parsed is None:
        return False
    if "score" in call.response_schema.get("properties", {}):
        try:
            return math.isfinite(float(completion.parsed["score"])) and math.isfinite(
                float(completion.parsed.get("confidence", 0.7))
            )
        except (ValueError, TypeError, KeyError):
            return False
    return True


def _elapsed_ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


def guard_judge_request(request, *, judge: str, model: str) -> None:
    context = GuardrailContext(
        tenant_slug=request.tenant_slug,
        run_id=request.run_id,
        criterion_key=request.criterion_key,
        judge=judge,
        model=model,
    )
    if request.instructions:
        pre = run_pre_call(request.instructions, context)
        if pre.blocking is not None:
            raise GuardrailBlocked(pre.blocking)
        if pre.redacted:
            request.instructions = pre.text

    for excerpt in request.excerpts or []:
        content = excerpt.get("content")
        if isinstance(content, str) and content:
            pre = run_pre_call(content, context)
            if pre.blocking is not None:
                raise GuardrailBlocked(pre.blocking)
            if pre.redacted:
                excerpt["content"] = pre.text


def guard_judge_verdict(verdict, request, *, judge: str, model: str) -> None:
    context = GuardrailContext(
        tenant_slug=request.tenant_slug,
        run_id=request.run_id,
        criterion_key=request.criterion_key,
        judge=judge,
        model=model,
    )
    parsed = {
        "score": verdict.score,
        "reasoning": verdict.reasoning,
        "confidence": verdict.confidence,
    }
    report = run_post_call(
        ModelResponse(text=verdict.reasoning, parsed=parsed),
        context,
    )
    findings = [f.as_dict() for f in report.findings]
    verdict.raw = {**verdict.raw, "guardrails": findings}
    if report.blocking is not None:
        raise GuardrailBlocked(report.blocking)


__all__ = ["complete", "guard_judge_request", "guard_judge_verdict"]
