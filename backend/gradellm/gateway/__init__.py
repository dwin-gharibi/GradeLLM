from __future__ import annotations

import threading

from gradellm.gateway.completion import Attempt, CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment, GatewayConfig, ModelGroup, RoutePolicy
from gradellm.gateway.errors import (
    ContentFiltered,
    FailureClass,
    GatewayError,
    GatewayExhausted,
    NoDeploymentAvailable,
)
from gradellm.gateway.router import Gateway

_default: Gateway | None = None
_default_lock = threading.Lock()


def default_gateway() -> Gateway:
    global _default
    with _default_lock:
        if _default is None:
            _default = Gateway()
        return _default


def reset_default_gateway() -> None:
    global _default
    with _default_lock:
        _default = None


def complete(request: CompletionRequest, **kwargs) -> CompletionResult:
    return default_gateway().complete(request, **kwargs)


def health(**kwargs) -> dict:
    return default_gateway().health(**kwargs)


__all__ = [
    "Attempt",
    "CompletionRequest",
    "CompletionResult",
    "ContentFiltered",
    "Deployment",
    "FailureClass",
    "Gateway",
    "GatewayConfig",
    "GatewayError",
    "GatewayExhausted",
    "ModelGroup",
    "NoDeploymentAvailable",
    "RoutePolicy",
    "complete",
    "default_gateway",
    "health",
    "reset_default_gateway",
]
