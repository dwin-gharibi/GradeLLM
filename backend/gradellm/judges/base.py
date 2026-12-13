from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol, runtime_checkable

import structlog

from gradellm.core.exceptions import JudgeError
from gradellm.core.registry import Registry
from gradellm.guardrails.base import GuardrailBlocked
from gradellm.llmcache.base import ModelCall, ModelCompletion
from gradellm.media.attachments import MediaAttachment

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class JudgeRequest:
    criterion_key: str
    criterion_title: str
    criterion_description: str
    max_score: float
    guidance: str = ""
    anchors: list[dict] = field(default_factory=list)
    mode: str = "balanced"
    instructions: str = ""
    excerpts: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    seed: int = 0
    tenant_slug: str = ""
    run_id: str = ""
    cache_salt: str = ""
    media: list[MediaAttachment] = field(default_factory=list, repr=False)


@dataclass(slots=True)
class JudgeVerdict:
    score: float
    max_score: float
    reasoning: str
    confidence: float = 0.7
    strengths: list[str] = field(default_factory=list)
    weaknesses: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    citations: list[str] = field(default_factory=list)
    model: str = ""
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: Decimal = Decimal("0")
    raw: dict = field(default_factory=dict)
    from_cache: bool = False
    guardrails: list[dict] = field(default_factory=list)

    @property
    def ratio(self) -> float:
        return max(0.0, min(1.0, self.score / self.max_score)) if self.max_score else 0.0


@runtime_checkable
class JudgeProvider(Protocol):
    name: str
    version: str
    model: str

    def judge(self, request: JudgeRequest) -> JudgeVerdict: ...


class BaseJudge:
    name: str = ""
    version: str = "0.1.0"
    model: str = ""
    price_per_mtok_in: float = 0.0
    price_per_mtok_out: float = 0.0
    supports_vision: bool = False
    deterministic: bool = False
    supports_structured_output: bool = False

    @property
    def costs_money(self) -> bool:
        return bool(self.price_per_mtok_in or self.price_per_mtok_out)

    @property
    def provider(self) -> str:
        return getattr(self, "PROVIDER", "") or type(self).__module__.rsplit(".", 1)[-1]

    def is_available(self) -> bool:
        return True

    def system_prompt(self, request: JudgeRequest) -> str:
        from gradellm.judges.prompts import build_system_prompt

        return build_system_prompt(request)

    def user_prompt(self, request: JudgeRequest) -> str:
        from gradellm.judges.prompts import build_user_prompt

        return build_user_prompt(request)

    def parse_verdict(self, payload: Any, request: JudgeRequest) -> JudgeVerdict:
        data = (
            payload
            if isinstance(payload, dict)
            else extract_json(payload, required_key="score")
        )
        if not isinstance(data, dict):
            raise JudgeError(f"{self.name}: could not parse a JSON verdict with a score")

        try:
            score = float(data["score"])
            confidence = float(data.get("confidence", 0.7))
            if not math.isfinite(score) or not math.isfinite(confidence):
                raise ValueError("non-finite verdict")
        except (KeyError, TypeError, ValueError) as exc:
            raise JudgeError(f"{self.name}: verdict has no usable score or confidence") from exc

        return JudgeVerdict(
            score=max(0.0, min(request.max_score, score)),
            max_score=request.max_score,
            reasoning=str(data.get("reasoning", "")).strip(),
            confidence=_clamp(confidence),
            strengths=_string_list(data.get("strengths")),
            weaknesses=_string_list(data.get("weaknesses")),
            suggestions=_string_list(data.get("suggestions")),
            citations=_string_list(data.get("citations")),
            model=self.model,
            raw=data,
        )

    def model_call(self, request: JudgeRequest, **fields: Any) -> ModelCall:
        defaults: dict[str, Any] = {
            "tenant_slug": request.tenant_slug,
            "provider": self.name,
            "model": self.model,
            "system_prompt": self.system_prompt(request),
            "user_prompt": self.user_prompt(request),
            "seed": request.seed or None,
            "run_id": request.run_id,
            "criterion_key": request.criterion_key,
        }
        defaults.update(fields)
        if request.cache_salt:
            defaults["extra"] = {
                **(defaults.get("extra") or {}),
                "cache_salt": request.cache_salt,
            }
        return ModelCall(**defaults)

    def complete(
        self, call: ModelCall, invoke: Callable[[], ModelCompletion]
    ) -> ModelCompletion:
        from gradellm.judges.pipeline import complete as run_model_call

        try:
            return run_model_call(call, invoke)
        except GuardrailBlocked as blocked:
            raise JudgeError(f"{self.name}: {blocked.finding.summary}") from blocked

    def apply_completion(self, verdict: JudgeVerdict, completion: ModelCompletion) -> None:
        verdict.from_cache = completion.from_cache
        verdict.guardrails = list(completion.guardrails)
        if completion.from_cache:
            verdict.cost_usd = Decimal("0")
            verdict.tokens_used = 0
            verdict.prompt_tokens = 0
            verdict.completion_tokens = 0
            verdict.raw = {
                **(verdict.raw or {}),
                "cached": True,
                "cached_produced_at": completion.produced_at,
                "cached_original_cost_usd": str(completion.original_cost_usd),
            }

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        cost = (
            input_tokens * self.price_per_mtok_in + output_tokens * self.price_per_mtok_out
        ) / 1_000_000
        return Decimal(str(round(cost, 6)))

    def judge(self, request: JudgeRequest) -> JudgeVerdict:  # pragma: no cover
        raise NotImplementedError


VERDICT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "score": {"type": "number"},
        "confidence": {"type": "number"},
        "reasoning": {"type": "string"},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "weaknesses": {"type": "array", "items": {"type": "string"}},
        "suggestions": {"type": "array", "items": {"type": "string"}},
        "citations": {"type": "array", "items": {"type": "string"}},
    },
    "required": [
        "score",
        "confidence",
        "reasoning",
        "strengths",
        "weaknesses",
        "suggestions",
        "citations",
    ],
    "additionalProperties": False,
}


def extract_json(text: str, *, required_key: str | None = None) -> dict | None:
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    decoder = json.JSONDecoder()
    for candidate in [fenced.group(1), text] if fenced else [text]:
        start = candidate.find("{")
        while start != -1:
            try:
                parsed, end = decoder.raw_decode(candidate, start)
            except json.JSONDecodeError:
                end = start + 1
            else:
                if isinstance(parsed, dict) and (
                    required_key is None or required_key in parsed
                ):
                    return parsed
            start = candidate.find("{", end)
    return None


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if str(item).strip()]


judge_registry: Registry[BaseJudge] = Registry("judge")


def register_judge(judge_cls: type[BaseJudge]) -> type[BaseJudge]:
    instance = judge_cls()
    judge_registry.register(
        instance.name, instance, version=instance.version, model=instance.model
    )
    return judge_cls


@dataclass(slots=True)
class JudgeSelection:
    selected: list[str]
    unavailable: list[str]

    @property
    def degraded(self) -> bool:
        return bool(self.unavailable)


def resolve_judges(requested: list[str], *, fallback: str | None = None) -> JudgeSelection:
    selected: list[str] = []
    unavailable: list[str] = []

    for name in dict.fromkeys(requested):
        judge = judge_registry.try_get(name)
        if judge is None:
            unavailable.append(name)
        elif judge_available(judge):
            selected.append(name)
        else:
            unavailable.append(name)

    if (
        not selected
        and fallback
        and fallback in judge_registry
        and judge_available(judge_registry.get(fallback))
    ):
        selected = [fallback]

    return JudgeSelection(selected=selected, unavailable=unavailable)


def judge_available(judge) -> bool:
    return judge_availability(judge)[0]


def judge_availability(judge) -> tuple[bool, str]:
    probe = getattr(judge, "is_available", None)
    if probe is None:
        return True, ""
    try:
        result = probe()
        if isinstance(result, tuple):
            return bool(result[0]), str(result[1] or "")
        return bool(result), "" if result else "no credentials configured"
    except Exception:
        return False, "Could not check this provider. Contact your workspace administrator."


def sandbox_capable(names, *, evidence=None) -> list[str]:
    from gradellm.judges.base import judge_registry

    usable, unusable = [], []
    for name in names:
        if name not in judge_registry:
            continue
        if hasattr(judge_registry.get(name), "judge_with_sandbox"):
            usable.append(name)
        else:
            unusable.append(name)

    if unusable and evidence is not None:
        evidence.observation(
            "judge.not_sandbox_capable",
            {"judges": unusable},
            summary=(
                f"{', '.join(unusable)} cannot be run against a sandbox, so "
                "they were left out of this step. Name a judge that can, or "
                "let them score from the evidence in a panel step instead."
            ),
        )
    return usable
