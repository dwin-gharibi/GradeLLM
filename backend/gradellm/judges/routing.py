from __future__ import annotations

import structlog

from gradellm import gateway
from gradellm.core.exceptions import (
    ConfigurationError,
    JudgeError,
    ProviderRateLimited,
    ProviderUnavailable,
)
from gradellm.gateway import (
    CompletionRequest,
    CompletionResult,
    ContentFiltered,
    FailureClass,
    GatewayExhausted,
)
from gradellm.judges.base import extract_json
from gradellm.llmcache.base import ModelCompletion

logger = structlog.get_logger(__name__)


def route_completion(
    judge, request: CompletionRequest, *, tenant_slug: str = ""
) -> CompletionResult:
    try:
        return gateway.complete(
            request,
            target=getattr(judge, "model_target", "") or "",
            deployment=judge.gateway_deployment(),
            tenant_slug=tenant_slug,
        )
    except ContentFiltered as exc:
        raise JudgeError(f"{judge.name}: {exc}") from exc
    except GatewayExhausted as exc:
        raise _as_pipeline_error(judge, exc) from exc


def as_model_completion(result: CompletionResult) -> ModelCompletion:
    return ModelCompletion(
        text=result.text,
        parsed=extract_json(result.text, required_key="score") if result.text else None,
        tokens_used=result.tokens_used,
        cost_usd=result.cost_usd,
        raw={
            **result.raw,
            "model": result.model,
            "prompt_tokens": result.input_tokens,
            "completion_tokens": result.output_tokens,
            "group": result.group,
            "deployment": result.deployment,
            "attempts": [attempt.as_dict() for attempt in result.attempts],
        },
        original_cost_usd=result.cost_usd,
        original_tokens=result.tokens_used,
    )


def judge_can_serve(judge, *, tenant=None) -> bool:
    router = gateway.default_gateway()
    target = getattr(judge, "model_target", "") or ""
    deployments = [judge.gateway_deployment()]
    if target:
        try:
            route = router.config(tenant=tenant).resolve(target)
        except ConfigurationError:
            pass
        else:
            deployments = list(route.group.deployments)

    for deployment in deployments:
        try:
            if router.transport(deployment).has_credential(deployment):
                return True
        except ConfigurationError:
            continue
    return False


def _as_pipeline_error(judge, exc: GatewayExhausted):
    if exc.failure == FailureClass.RATE_LIMIT:
        return ProviderRateLimited(exc.group or judge.name, exc.retry_after)
    if exc.failure == FailureClass.TRANSPORT:
        return ProviderUnavailable(str(exc))
    if exc.failure == FailureClass.AUTH:
        return ConfigurationError(f"{judge.name}: {exc}")
    return JudgeError(f"{judge.name}: {exc}")


__all__ = ["as_model_completion", "judge_can_serve", "route_completion"]
