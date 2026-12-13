from __future__ import annotations

import os

from gradellm.gateway import CompletionRequest, Deployment
from gradellm.judges.base import VERDICT_SCHEMA, BaseJudge
from gradellm.judges.routing import as_model_completion, route_completion


class LiteLLMJudge(BaseJudge):
    name = "litellm"
    provider = "litellm"
    accepts_native_media = True
    supports_vision = True
    structured_output = False
    model_setting = "LITELLM_MODEL"
    default_model = "meta/muse-ember-1.1:free"

    @property
    def model(self):
        return os.environ.get(self.model_setting) or self.default_model

    def gateway_deployment(self):
        return Deployment(
            name=self.name,
            provider="litellm",
            model=self.model,
            api_key_env="LITELLM_API_KEY",
            group=self.name,
        )

    def is_available(self):
        return bool(os.environ.get("LITELLM_BASE_URL") and os.environ.get("LITELLM_API_KEY"))

    def judge(self, request):
        media = request.media if self.supports_vision else []
        call = self.model_call(
            request,
            temperature=0,
            max_tokens=8192,
            response_schema=VERDICT_SCHEMA,
            response_format="json_schema" if self.structured_output else "prompt_json",
            extra={
                "proxy": os.environ.get("LITELLM_BASE_URL", ""),
                "media": [item.fingerprint for item in media],
            },
        )
        prompt = CompletionRequest(
            system=call.system_prompt,
            user=call.user_prompt,
            max_tokens=8192,
            seed=call.seed,
            response_schema=VERDICT_SCHEMA,
            prefer_structured=self.structured_output,
            media=media,
        )
        completion = self.complete(
            call,
            lambda: as_model_completion(
                route_completion(self, prompt, tenant_slug=request.tenant_slug)
            ),
        )
        verdict = self.parse_verdict(completion.text, request)
        verdict.model = completion.raw.get("model") or self.model
        verdict.tokens_used = completion.tokens_used
        verdict.prompt_tokens = completion.raw.get("prompt_tokens", 0)
        verdict.completion_tokens = completion.raw.get("completion_tokens", 0)
        verdict.cost_usd = completion.cost_usd
        verdict.raw.update(
            {"provider": "litellm", "generation_id": completion.raw.get("generation_id")}
        )
        self.apply_completion(verdict, completion)
        return verdict


class LiteLLMTextJudge(LiteLLMJudge):
    name = "litellm-text"
    accepts_native_media = False
    supports_vision = False
    structured_output = True
    model_setting = "LITELLM_TEXT_MODEL"
    default_model = "nvidia/nemotron-3.5-lightning:free"
