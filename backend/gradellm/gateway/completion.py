from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from gradellm.media.attachments import MediaAttachment


@dataclass(slots=True)
class CompletionRequest:
    system: str
    user: str
    max_tokens: int = 4096
    temperature: float = 0.0
    seed: int | None = None
    response_schema: dict | None = None
    prefer_structured: bool = True
    reasoning_max_tokens: int = 0
    effort: str = ""
    server_fallbacks: bool = False
    timeout_s: float = 120.0
    media: list[MediaAttachment] = field(default_factory=list, repr=False)


@dataclass(slots=True)
class Attempt:
    group: str
    deployment: str
    model: str
    outcome: str
    latency_s: float = 0.0
    failure: str = ""
    detail: str = ""

    def as_dict(self) -> dict:
        return {
            "group": self.group,
            "deployment": self.deployment,
            "model": self.model,
            "outcome": self.outcome,
            "latency_s": round(self.latency_s, 3),
            "failure": self.failure,
            "detail": self.detail[:200],
        }


@dataclass(slots=True)
class CompletionResult:
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    tokens_used: int = 0
    cost_usd: Decimal = Decimal("0")
    raw: dict = field(default_factory=dict)

    group: str = ""
    deployment: str = ""
    attempts: tuple[Attempt, ...] = ()

    @property
    def failed_over(self) -> bool:
        return len(self.attempts) > 1


__all__ = ["Attempt", "CompletionRequest", "CompletionResult"]
