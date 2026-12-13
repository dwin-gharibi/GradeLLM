from __future__ import annotations

import os
from dataclasses import dataclass

import structlog
from langchain_core.language_models.chat_models import BaseChatModel

from gradellm.core.exceptions import ConfigurationError

logger = structlog.get_logger(__name__)

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

DEFAULT_MODEL_SPEC = "openrouter:nvidia/nemotron-3.5-lightning:free"

DEFAULT_MAX_TOKENS = 12288

DEFAULT_REASONING_TOKENS = 8192

DEFAULT_TIMEOUT_S = 180

CREDENTIAL_ENV: dict[str, tuple[str, ...]] = {
    "openrouter": ("OPENROUTER_API_KEY",),
    "litellm": ("LITELLM_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
}

ATTRIBUTION_HEADERS = {
    "HTTP-Referer": "https://github.com/dwin-gharibi/GradeLLM",
    "X-Title": "GradeLLM",
}


class ModelUnavailable(ConfigurationError):
    pass


@dataclass(frozen=True, slots=True)
class ModelSpec:
    backend: str
    model: str

    @classmethod
    def parse(cls, spec: str) -> ModelSpec:
        backend, separator, model = spec.partition(":")
        if not separator or not model.strip():
            raise ModelUnavailable(
                f"{spec!r} is not a model spec; write it as 'backend:model', "
                f"e.g. {DEFAULT_MODEL_SPEC!r}"
            )
        backend = backend.strip().lower()
        if backend not in CREDENTIAL_ENV:
            raise ModelUnavailable(
                f"unknown agent model backend {backend!r}; "
                f"supported: {', '.join(sorted(CREDENTIAL_ENV))}"
            )
        return cls(backend=backend, model=model.strip())

    def __str__(self) -> str:
        return f"{self.backend}:{self.model}"

    @property
    def credential_present(self) -> bool:
        return bool(self.backend != "litellm" or os.environ.get("LITELLM_BASE_URL")) and any(
            os.environ.get(name) for name in CREDENTIAL_ENV[self.backend]
        )

    @property
    def missing_credential(self) -> str:
        if self.backend == "litellm" and not os.environ.get("LITELLM_BASE_URL"):
            return "LITELLM_BASE_URL"
        return " or ".join(CREDENTIAL_ENV[self.backend])


def default_model_spec() -> str:
    return str(_config("AGENT_MODEL", DEFAULT_MODEL_SPEC) or DEFAULT_MODEL_SPEC)


def backend_available(spec: str | None = None) -> tuple[bool, str]:
    try:
        parsed = ModelSpec.parse(spec or default_model_spec())
    except ModelUnavailable as exc:
        return False, str(exc)
    if not parsed.credential_present:
        return False, f"{parsed.missing_credential} is not set"
    return True, ""


def describe_backends() -> list[dict]:
    return [
        {
            "backend": backend,
            "credential": " or ".join(names),
            "available": ModelSpec(backend, "").credential_present,
        }
        for backend, names in sorted(CREDENTIAL_ENV.items())
    ]


def resolve_chat_model(
    spec: str | BaseChatModel | None = None,
    *,
    max_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    temperature: float = 0.0,
    seed: int = 0,
    timeout_s: int | None = None,
) -> BaseChatModel:
    if isinstance(spec, BaseChatModel):
        return spec

    parsed = ModelSpec.parse(spec or default_model_spec())
    if not parsed.credential_present:
        raise ModelUnavailable(
            f"{parsed} cannot run here: {parsed.missing_credential} is not set"
        )

    budget = max_tokens or int(_config("AGENT_MAX_TOKENS", DEFAULT_MAX_TOKENS))
    reasoning = reasoning_tokens or int(
        _config("AGENT_REASONING_TOKENS", DEFAULT_REASONING_TOKENS)
    )
    timeout = timeout_s or int(_config("AGENT_TIMEOUT_S", DEFAULT_TIMEOUT_S))

    if parsed.backend == "litellm":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=parsed.model,
            base_url=os.environ["LITELLM_BASE_URL"],
            api_key=os.environ["LITELLM_API_KEY"],
            temperature=temperature,
            max_tokens=budget,
            timeout=timeout,
        )
    if parsed.backend == "openrouter":
        return _openrouter_model(parsed, budget, reasoning, temperature, seed, timeout)
    return _anthropic_model(parsed, budget, temperature, timeout)


def _openrouter_model(
    spec: ModelSpec,
    max_tokens: int,
    reasoning_tokens: int,
    temperature: float,
    seed: int,
    timeout_s: int,
) -> BaseChatModel:
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=spec.model,
        base_url=OPENROUTER_BASE_URL,
        api_key=os.environ["OPENROUTER_API_KEY"],
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout_s,
        seed=seed or None,
        default_headers=ATTRIBUTION_HEADERS,
        extra_body={
            "reasoning": {"max_tokens": min(reasoning_tokens, max(max_tokens - 2000, 256))},
            "usage": {"include": True},
        },
    )


def _anthropic_model(
    spec: ModelSpec, max_tokens: int, temperature: float, timeout_s: int
) -> BaseChatModel:
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(
        model=spec.model,
        temperature=temperature,
        max_tokens=max_tokens,
        timeout=timeout_s,
    )


def _config(key: str, default: object) -> object:
    from django.conf import settings

    return getattr(settings, "GRADELLM", {}).get(key, default)


__all__ = [
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_MODEL_SPEC",
    "DEFAULT_REASONING_TOKENS",
    "ModelSpec",
    "ModelUnavailable",
    "backend_available",
    "default_model_spec",
    "describe_backends",
    "resolve_chat_model",
]
