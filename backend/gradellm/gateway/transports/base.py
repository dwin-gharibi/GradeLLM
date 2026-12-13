from __future__ import annotations

import json

from gradellm.core.registry import Registry
from gradellm.gateway.completion import CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment


class BaseTransport:
    name: str = ""

    def complete(
        self, deployment: Deployment, request: CompletionRequest
    ) -> CompletionResult:  # pragma: no cover
        raise NotImplementedError

    def has_credential(self, deployment: Deployment) -> bool:
        return deployment.has_credential()


CONTEXT_LENGTH_MARKERS = (
    "context length",
    "context_length",
    "maximum context",
    "too many tokens",
    "prompt is too long",
    "reduce the length",
)


def schema_instruction(schema: dict) -> str:
    return (
        "Reply with a single JSON object and nothing else - no prose, "
        "no markdown fence - matching this JSON Schema exactly:\n"
        f"{json.dumps(schema, ensure_ascii=False)}"
    )


transport_registry: Registry[BaseTransport] = Registry("model transport")


__all__ = [
    "CONTEXT_LENGTH_MARKERS",
    "BaseTransport",
    "schema_instruction",
    "transport_registry",
]
