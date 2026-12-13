from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import Decimal

from gradellm.core.hashing import stable_hash

KEY_VERSION = "1"
KEY_PREFIX = "modelcache"


@dataclass(frozen=True, slots=True)
class ModelCall:
    tenant_slug: str
    provider: str
    model: str
    system_prompt: str
    user_prompt: str
    temperature: float = 0.0
    top_p: float | None = None
    max_tokens: int = 0
    seed: int | None = None
    stop: tuple[str, ...] = ()
    response_format: str = "text"
    response_schema: dict | None = None
    reasoning_max_tokens: int = 0
    extra: dict = field(default_factory=dict)

    run_id: str = ""
    criterion_key: str = ""


@dataclass(slots=True)
class ModelCompletion:
    text: str = ""
    parsed: dict | None = None
    tokens_used: int = 0
    cost_usd: Decimal = Decimal("0")
    raw: dict = field(default_factory=dict)
    latency_ms: int = 0

    from_cache: bool = False
    produced_at: str = ""
    original_cost_usd: Decimal = Decimal("0")
    original_tokens: int = 0
    guardrails: list[dict] = field(default_factory=list)

    @property
    def finish_reason(self) -> str:
        return str(self.raw.get("finish_reason") or "")

    @property
    def is_empty(self) -> bool:
        return not self.text.strip() and not self.parsed

    def to_entry(self) -> dict:
        return {
            "version": KEY_VERSION,
            "text": self.text,
            "parsed": self.parsed,
            "raw": self.raw,
            "guardrails": self.guardrails,
            "produced_at": self.produced_at,
            "cost_usd": str(self.original_cost_usd or self.cost_usd),
            "tokens": self.original_tokens or self.tokens_used,
            "latency_ms": self.latency_ms,
        }

    @classmethod
    def from_entry(cls, entry: dict) -> ModelCompletion:
        return cls(
            text=str(entry.get("text") or ""),
            parsed=entry.get("parsed"),
            tokens_used=0,
            cost_usd=Decimal("0"),
            raw=dict(entry.get("raw") or {}),
            latency_ms=int(entry.get("latency_ms") or 0),
            from_cache=True,
            produced_at=str(entry.get("produced_at") or ""),
            original_cost_usd=Decimal(str(entry.get("cost_usd") or "0")),
            original_tokens=int(entry.get("tokens") or 0),
            guardrails=list(entry.get("guardrails") or []),
        )


def key_fields(call: ModelCall) -> dict:
    return {
        "v": KEY_VERSION,
        "tenant": call.tenant_slug,
        "provider": call.provider,
        "model": call.model,
        "system": call.system_prompt,
        "user": call.user_prompt,
        "temperature": call.temperature,
        "top_p": call.top_p,
        "max_tokens": call.max_tokens,
        "seed": call.seed,
        "stop": list(call.stop),
        "response_format": call.response_format,
        "response_schema": call.response_schema,
        "reasoning_max_tokens": call.reasoning_max_tokens,
        "extra": call.extra,
    }


def tenant_namespace(tenant_slug: str) -> str:
    return hashlib.sha256(tenant_slug.encode("utf-8")).hexdigest()[:16]


def cache_key(call: ModelCall) -> str | None:
    if not call.tenant_slug:
        return None
    digest = stable_hash(key_fields(call))
    return f"{KEY_PREFIX}:{KEY_VERSION}:{tenant_namespace(call.tenant_slug)}:{digest}"
