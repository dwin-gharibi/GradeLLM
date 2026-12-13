from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from django.conf import settings

from gradellm.core.hashing import short_hash
from gradellm.core.registry import Registry
from gradellm.llmcache.base import ModelCall, ModelCompletion

logger = structlog.get_logger(__name__)

OK = "ok"
CACHE_HIT = "cache_hit"
BLOCKED = "blocked"
ERROR = "error"
UNAVAILABLE = "unavailable"
OUTCOMES = (OK, CACHE_HIT, BLOCKED, ERROR, UNAVAILABLE)


@dataclass(slots=True)
class ModelCallEvent:
    call: ModelCall
    outcome: str
    latency_ms: int = 0
    completion: ModelCompletion | None = None
    error: str = ""
    guardrails: list[dict] = field(default_factory=list)

    @property
    def cache_hit(self) -> bool:
        return bool(self.completion and self.completion.from_cache)

    @property
    def cost_usd(self) -> Decimal:
        return self.completion.cost_usd if self.completion else Decimal("0")

    @property
    def tokens_used(self) -> int:
        return self.completion.tokens_used if self.completion else 0

    def payload(self, *, include_prompts: bool | None = None) -> dict:
        if include_prompts is None:
            include_prompts = bool(
                getattr(settings, "GRADELLM", {}).get("CALLBACK_INCLUDE_PROMPTS", False)
            )

        call = self.call
        completion = self.completion
        body: dict = {
            "tenant": call.tenant_slug,
            "run_id": call.run_id,
            "criterion": call.criterion_key,
            "judge": call.provider,
            "model": call.model,
            "outcome": self.outcome,
            "latency_ms": self.latency_ms,
            "cache_hit": self.cache_hit,
            "cost_usd": str(self.cost_usd),
            "tokens_used": self.tokens_used,
            "request": {
                "temperature": call.temperature,
                "max_tokens": call.max_tokens,
                "response_format": call.response_format,
                "seed": call.seed,
                "system_prompt_sha": short_hash(call.system_prompt),
                "system_prompt_chars": len(call.system_prompt),
                "user_prompt_sha": short_hash(call.user_prompt),
                "user_prompt_chars": len(call.user_prompt),
            },
            "guardrails": self.guardrails,
        }
        if self.error:
            body["error"] = self.error
        if completion is not None:
            body["response"] = {
                "chars": len(completion.text),
                "sha": short_hash(completion.text),
                "finish_reason": completion.finish_reason,
                "produced_at": completion.produced_at,
                "original_cost_usd": str(completion.original_cost_usd),
            }
        if include_prompts:
            body["request"]["system_prompt"] = call.system_prompt
            body["request"]["user_prompt"] = call.user_prompt
            if completion is not None:
                body["response"]["text"] = completion.text
        return body


class BaseCallback:
    name: str = ""
    version: str = "0.1.0"
    description: str = ""

    def is_available(self) -> bool:
        return True

    def on_model_call(self, event: ModelCallEvent) -> None:  # pragma: no cover
        raise NotImplementedError

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{type(self).__name__} {self.name}@{self.version}>"


callback_registry: Registry[BaseCallback] = Registry("model-call callback")


def register_callback(callback_cls: type[BaseCallback]) -> type[BaseCallback]:
    instance = callback_cls()
    if not instance.name:
        raise ValueError(f"{callback_cls.__name__} must define a name")
    callback_registry.register(instance.name, instance, version=instance.version)
    return callback_cls


def active_callbacks() -> list[BaseCallback]:
    active: list[BaseCallback] = []
    for name in getattr(settings, "GRADELLM", {}).get("MODEL_CALL_CALLBACKS") or []:
        callback = callback_registry.try_get(name)
        if callback is None:
            logger.warning("callback.unknown", callback=name)
            continue
        if callback.is_available():
            active.append(callback)
    return active


def emit(event: ModelCallEvent) -> None:
    for callback in active_callbacks():
        try:
            callback.on_model_call(event)
        except Exception:
            logger.exception("callback.failed", callback=callback.name)


__all__ = [
    "BLOCKED",
    "CACHE_HIT",
    "ERROR",
    "OK",
    "OUTCOMES",
    "UNAVAILABLE",
    "BaseCallback",
    "ModelCallEvent",
    "active_callbacks",
    "callback_registry",
    "emit",
    "register_callback",
]
