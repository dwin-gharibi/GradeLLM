from __future__ import annotations

from decimal import Decimal

import structlog

from gradellm.gateway import CompletionRequest, Deployment
from gradellm.judges.base import VERDICT_SCHEMA, BaseJudge, JudgeRequest, JudgeVerdict
from gradellm.judges.routing import as_model_completion, judge_can_serve, route_completion
from gradellm.llmcache.base import ModelCompletion

logger = structlog.get_logger(__name__)

API_KEY_ENV = "ANTHROPIC_API_KEY"


class AnthropicJudge(BaseJudge):
    name = "claude"
    version = "0.2.0"
    model = "claude-opus-5"
    price_per_mtok_in = 5.0
    price_per_mtok_out = 25.0
    supports_vision = True

    effort = "high"
    max_tokens = 8000
    use_fallbacks = True
    model_target = "panel-careful"
    context_window = 200_000

    def __init__(self, *, model: str | None = None, effort: str | None = None) -> None:
        if model:
            self.model = model
            self.model_target = ""
        if effort:
            self.effort = effort

    def is_available(self) -> bool:
        return judge_can_serve(self)

    def gateway_deployment(self) -> Deployment:
        return Deployment(
            name=self.model,
            provider="anthropic",
            model=self.model,
            api_key_env=API_KEY_ENV,
            price_per_mtok_in=self.price_per_mtok_in,
            price_per_mtok_out=self.price_per_mtok_out,
            context_window=self.context_window,
            group=self.name,
        )

    def completion_request(self, request: JudgeRequest) -> CompletionRequest:
        return CompletionRequest(
            system=self.system_prompt(request),
            user=self.user_prompt(request),
            max_tokens=self.max_tokens,
            seed=request.seed or None,
            response_schema=VERDICT_SCHEMA,
            effort=self.effort,
            server_fallbacks=self.use_fallbacks,
        )

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        completion_request = self.completion_request(request)
        call = self.model_call(
            request,
            model=self.model_target or self.model,
            max_tokens=self.max_tokens,
            response_format="json_schema",
            response_schema=VERDICT_SCHEMA,
            extra={
                "effort": self.effort,
                "thinking": "adaptive",
                "fallbacks": self.use_fallbacks,
            },
        )
        completion = self.complete(
            call,
            lambda: self._invoke(completion_request, tenant_slug=request.tenant_slug),
        )

        verdict = self.parse_verdict(completion.parsed or completion.text, request)
        verdict.model = str(completion.raw.get("model") or self.model)
        verdict.prompt_tokens = int(completion.raw.get("prompt_tokens") or 0)
        verdict.completion_tokens = int(completion.raw.get("completion_tokens") or 0)
        verdict.tokens_used = completion.tokens_used
        verdict.cost_usd = completion.cost_usd
        self.apply_completion(verdict, completion)
        logger.info(
            "judge.completed",
            judge=self.name,
            model=verdict.model,
            criterion=request.criterion_key,
            score=verdict.score,
            confidence=verdict.confidence,
            tokens=verdict.tokens_used,
            cached=verdict.from_cache,
        )
        return verdict

    def _invoke(
        self, completion_request: CompletionRequest, *, tenant_slug: str = ""
    ) -> ModelCompletion:
        return as_model_completion(
            route_completion(self, completion_request, tenant_slug=tenant_slug)
        )


class AnthropicFastJudge(AnthropicJudge):
    name = "claude-fast"
    model = "claude-sonnet-5"
    model_target = "panel-fast"
    price_per_mtok_in = 3.0
    price_per_mtok_out = 15.0
    effort = "medium"
    max_tokens = 4000


class AnthropicDeepJudge(AnthropicJudge):
    name = "claude-deep"
    model = "claude-fable-5"
    price_per_mtok_in = 10.0
    price_per_mtok_out = 50.0
    effort = "xhigh"
    max_tokens = 16000
    model_target = "claude-latest"


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    prices = {
        "claude-fable-5": (10.0, 50.0),
        "claude-opus-5": (5.0, 25.0),
        "claude-sonnet-5": (3.0, 15.0),
        "claude-haiku-4-5": (1.0, 5.0),
    }
    price_in, price_out = prices.get(model, (5.0, 25.0))
    total = (input_tokens * price_in + output_tokens * price_out) / 1_000_000
    return Decimal(str(round(total, 6)))
