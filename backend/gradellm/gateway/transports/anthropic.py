from __future__ import annotations

import threading
from decimal import Decimal

import structlog

from gradellm.core.exceptions import ConfigurationError
from gradellm.gateway.completion import CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment
from gradellm.gateway.errors import DeploymentFailure, FailureClass
from gradellm.gateway.transports.base import CONTEXT_LENGTH_MARKERS, BaseTransport

logger = structlog.get_logger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"


def has_credentials(client) -> bool:
    return bool(
        getattr(client, "api_key", None)
        or getattr(client, "auth_token", None)
        or getattr(client, "credentials", None)
    )


class AnthropicTransport(BaseTransport):
    name = "anthropic"

    def __init__(self) -> None:
        self._clients: dict[str, object] = {}
        self._lock = threading.Lock()

    def client(self, deployment: Deployment):
        key = deployment.api_key_env or ""
        with self._lock:
            existing = self._clients.get(key)
            if existing is not None:
                return existing

        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise ConfigurationError(
                "the 'anthropic' package is required for the anthropic transport"
            ) from exc

        credential = deployment.credential()
        client = (
            anthropic.Anthropic(api_key=credential) if credential else anthropic.Anthropic()
        )
        with self._lock:
            self._clients[key] = client
        return client

    def has_credential(self, deployment: Deployment) -> bool:
        if deployment.has_credential():
            return True
        try:
            return has_credentials(self.client(deployment))
        except ConfigurationError:
            return False

    def complete(self, deployment: Deployment, request: CompletionRequest) -> CompletionResult:
        import anthropic

        params = {
            "model": deployment.model,
            "max_tokens": request.max_tokens,
            "system": [
                {
                    "type": "text",
                    "text": request.system,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": request.user}],
            "thinking": {"type": "adaptive"},
        }
        output_config: dict = {}
        if request.effort:
            output_config["effort"] = request.effort
        if request.response_schema:
            output_config["format"] = {
                "type": "json_schema",
                "schema": request.response_schema,
            }
        if output_config:
            params["output_config"] = output_config

        client = self.client(deployment)
        try:
            if request.server_fallbacks:
                response = client.beta.messages.create(
                    betas=[FALLBACK_BETA], fallbacks="default", **params
                )
            else:
                response = client.messages.create(**params)
        except anthropic.RateLimitError as exc:
            retry_after = exc.response.headers.get("retry-after") if exc.response else None
            raise DeploymentFailure(
                FailureClass.RATE_LIMIT,
                "anthropic rate limited",
                retry_after=float(retry_after) if retry_after else None,
                status=429,
            ) from exc
        except anthropic.APIStatusError as exc:
            raise _from_status_error(exc) from exc
        except anthropic.APIConnectionError as exc:
            raise DeploymentFailure(
                FailureClass.TRANSPORT, "anthropic connection failed"
            ) from exc

        if response.stop_reason == "refusal":
            category = getattr(response.stop_details, "category", None)
            raise DeploymentFailure(
                FailureClass.CONTENT_FILTER,
                "the model declined to answer"
                + (f" (category: {category})" if category else ""),
            )

        text = "".join(block.text for block in response.content if block.type == "text")
        if not text.strip():
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, f"empty response (stop={response.stop_reason})"
            )

        input_tokens = response.usage.input_tokens
        output_tokens = response.usage.output_tokens
        return CompletionResult(
            text=text,
            model=getattr(response, "model", deployment.model),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            tokens_used=input_tokens + output_tokens,
            cost_usd=estimate_cost(deployment, input_tokens, output_tokens),
            raw={"stop_reason": response.stop_reason},
        )


def estimate_cost(deployment: Deployment, input_tokens: int, output_tokens: int) -> Decimal:
    cost = (
        input_tokens * deployment.price_per_mtok_in
        + output_tokens * deployment.price_per_mtok_out
    ) / 1_000_000
    return Decimal(str(round(cost, 6)))


def _from_status_error(exc) -> DeploymentFailure:
    status = getattr(exc, "status_code", 0) or 0
    message = str(getattr(exc, "message", "") or exc)
    if status in (401, 403):
        return DeploymentFailure(
            FailureClass.AUTH, f"anthropic refused the credential ({status})", status=status
        )
    if status >= 500:
        return DeploymentFailure(FailureClass.TRANSPORT, f"anthropic {status}", status=status)
    lowered = message.lower()
    if any(marker in lowered for marker in CONTEXT_LENGTH_MARKERS):
        return DeploymentFailure(FailureClass.CONTEXT_LENGTH, message, status=status)
    return DeploymentFailure(FailureClass.INVALID_REQUEST, message, status=status)


__all__ = ["AnthropicTransport", "estimate_cost", "has_credentials"]
