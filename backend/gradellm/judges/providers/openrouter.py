from __future__ import annotations

import os

import structlog

from gradellm.gateway import CompletionRequest, Deployment
from gradellm.gateway.transports.openrouter import (
    ANSWER_RESERVE_TOKENS,
    structured_output_supported,
)
from gradellm.judges.base import (
    VERDICT_SCHEMA,
    BaseJudge,
    JudgeError,
    JudgeRequest,
    JudgeVerdict,
)
from gradellm.judges.routing import as_model_completion, route_completion
from gradellm.llmcache.base import ModelCompletion

logger = structlog.get_logger(__name__)

API_KEY_ENV = "OPENROUTER_API_KEY"


class OpenRouterJudge(BaseJudge):
    name = "openrouter"
    version = "0.1.0"
    model = "liquid/lfm-3-1.7b:free"
    price_per_mtok_in = 0.0
    price_per_mtok_out = 0.0
    supports_vision = False

    max_tokens = 16384
    reasoning_max_tokens = 8192
    temperature = 0.0
    timeout_s = 120
    prefers_structured_output = True
    context_window = 0
    model_target = ""

    def __init__(self, *, model: str | None = None, api_key: str | None = None) -> None:
        if model:
            self.model = model
        self._api_key = api_key

    @property
    def api_key(self) -> str | None:
        return self._api_key or os.environ.get(API_KEY_ENV)

    def is_available(self) -> bool:
        return bool(self.api_key)

    def gateway_deployment(self) -> Deployment:
        return Deployment(
            name=self.model.rsplit("/", 1)[-1],
            provider="openrouter",
            model=self.model,
            api_key_env=API_KEY_ENV,
            api_key=self._api_key or "",
            context_window=self.context_window,
            group=self.name,
        )

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        structured = structured_output_supported(
            self.model, prefer=self.prefers_structured_output
        )
        completion = self._completion(request, structured=structured)
        return self._verdict(completion, request)

    def _completion(self, request: JudgeRequest, *, structured: bool) -> ModelCompletion:
        system = self.system_prompt(request)
        user = self.user_prompt(request)
        call = self.model_call(
            request,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            response_format="json_schema" if structured else "prompt_json",
            response_schema=VERDICT_SCHEMA,
            reasoning_max_tokens=self._reasoning_budget(),
            system_prompt=system,
            user_prompt=user,
        )
        completion_request = CompletionRequest(
            system=system,
            user=user,
            max_tokens=self.max_tokens,
            temperature=self.temperature,
            seed=request.seed or None,
            response_schema=VERDICT_SCHEMA,
            prefer_structured=structured,
            reasoning_max_tokens=self.reasoning_max_tokens,
            timeout_s=self.timeout_s,
        )
        return self.complete(
            call,
            lambda: as_model_completion(
                route_completion(self, completion_request, tenant_slug=request.tenant_slug)
            ),
        )

    def _explain(self, error: JudgeError, completion: ModelCompletion, raw: dict) -> JudgeError:
        if str(raw.get("finish_reason") or "") not in TRUNCATED:
            return error
        if str(completion.text or "").strip():
            return JudgeError(
                f"{self.name}: {self.model} was cut off at {self.max_tokens} tokens "
                "part-way through its answer. Raise this judge's max_tokens, or "
                "choose a model that answers in less."
            )
        return JudgeError(
            f"{self.name}: {self.model} spent its whole {self.max_tokens}-token "
            "budget thinking and returned no answer. This is a reasoning model; "
            "give it a larger max_tokens or use one that answers directly."
        )

    def _reasoning_budget(self) -> int:
        if not self.reasoning_max_tokens:
            return 0
        return min(self.reasoning_max_tokens, max(self.max_tokens - ANSWER_RESERVE_TOKENS, 256))

    def _verdict(self, completion: ModelCompletion, request: JudgeRequest) -> JudgeVerdict:
        raw = completion.raw or {}
        try:
            verdict = self.parse_verdict(completion.text, request)
        except JudgeError as exc:
            raise self._explain(exc, completion, raw) from exc
        verdict.model = str(raw.get("model") or self.model)
        verdict.prompt_tokens = int(raw.get("prompt_tokens") or 0)
        verdict.completion_tokens = int(raw.get("completion_tokens") or 0)
        verdict.tokens_used = completion.tokens_used
        verdict.cost_usd = completion.cost_usd
        verdict.raw = {**(verdict.raw or {}), **_provenance(raw)}
        self.apply_completion(verdict, completion)
        return verdict


TRUNCATED = frozenset({"length", "max_tokens", "MAX_TOKENS"})


def _provenance(raw: dict) -> dict:
    return {
        "provider": raw.get("provider"),
        "generation_id": raw.get("generation_id"),
        "finish_reason": raw.get("finish_reason"),
        "deployment": raw.get("deployment"),
    }


class LiquidFreeJudge(OpenRouterJudge):
    name = "or-liquid-free"
    model = "liquid/lfm-3-1.7b:free"
    max_tokens = 12288
    reasoning_max_tokens = 8192
    context_window = 262_144


class LingFreeJudge(OpenRouterJudge):
    name = "or-ling-free"
    model = "meta/muse-ember-1.1:free"
    prefers_structured_output = False
    context_window = 1_048_576
    max_tokens = 16384
    reasoning_max_tokens = 10240


class NemotronFreeJudge(OpenRouterJudge):
    name = "or-nemotron-free"
    version = "0.2.0"
    model = "nvidia/nemotron-3.5-lightning:free"
    prefers_structured_output = False
    reasoning_max_tokens = 1024
    max_tokens = 6144
    timeout_s = 180
    context_window = 1_000_000

    def system_prompt(self, request: JudgeRequest) -> str:
        return (
            super().system_prompt(request)
            + "\nKeep the explanation under 120 words. Include at most three distinct "
            "items per list. Use empty lists when there are no findings."
        )


class GemmaFreeJudge(OpenRouterJudge):
    name = "or-gemma-free"
    model = "google/gemma-4-31b-it:free"
    prefers_structured_output = False
    max_tokens = 8192
    reasoning_max_tokens = 4096
    context_window = 262_144


class NemotronSuperFreeJudge(OpenRouterJudge):
    name = "or-nemotron-super-free"
    model = "nvidia/nemotron-3.5-super-vl:free"
    max_tokens = 12288
    reasoning_max_tokens = 6144
    timeout_s = 180
    context_window = 1_000_000


class FlintFreeJudge(OpenRouterJudge):
    name = "or-flint-free"
    model = "recursive/flint-v1.1:free"
    prefers_structured_output = False
    max_tokens = 12288
    reasoning_max_tokens = 6144
    timeout_s = 180
    context_window = 262_144


class GlmFreeJudge(OpenRouterJudge):
    name = "or-glm-free"
    model = "z-ai/glm-5.3:free"
    max_tokens = 12288
    reasoning_max_tokens = 6144
    timeout_s = 180
    context_window = 1_048_576


class QwenJudge(OpenRouterJudge):
    name = "or-qwen"
    model = "qwen/qwen3-max"
    max_tokens = 16384
    context_window = 262_144


class GeminiJudge(OpenRouterJudge):
    name = "or-gemini"
    model = "google/gemini-2.5-flash"
    max_tokens = 16384
    context_window = 1_048_576


class MistralNemoJudge(OpenRouterJudge):
    name = "or-mistral-cheap"
    model = "mistralai/mistral-nemo"
    max_tokens = 12288
    context_window = 131_072


class LlamaCheapJudge(OpenRouterJudge):
    name = "or-llama-cheap"
    model = "meta-llama/llama-3.1-8b-instruct"
    max_tokens = 12288
    context_window = 131_072


class QwenFlashJudge(OpenRouterJudge):
    name = "or-qwen-cheap"
    model = "qwen/qwen3.7-flash"
    max_tokens = 16384
    context_window = 1_000_000


class GptOssJudge(OpenRouterJudge):
    name = "or-gptoss-cheap"
    model = "openai/gpt-oss-20b"
    max_tokens = 16384
    context_window = 131_072


class DeepSeekFlashJudge(OpenRouterJudge):
    name = "or-deepseek-cheap"
    model = "deepseek/deepseek-v4-flash-0731"
    max_tokens = 16384
    context_window = 1_310_720
