from __future__ import annotations

import json
import threading
from decimal import Decimal
from typing import Any

import requests
import structlog

from gradellm.gateway.completion import CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment
from gradellm.gateway.errors import DeploymentFailure, FailureClass
from gradellm.gateway.transports.base import (
    CONTEXT_LENGTH_MARKERS,
    BaseTransport,
    schema_instruction,
)

logger = structlog.get_logger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"

ATTRIBUTION_HEADERS = {
    "HTTP-Referer": "https://github.com/dwin-gharibi/GradeLLM",
    "X-Title": "GradeLLM",
}

_STRUCTURED_OUTPUT_SUPPORT: dict[str, bool] = {}
_SUPPORT_LOCK = threading.Lock()

_NO_STRUCTURED_OUTPUT_MARKERS = (
    "structured outputs not support",
    "structured output is not supported",
    "response_format",
    "json_schema",
)

ANSWER_RESERVE_TOKENS = 2000

RETRY_BUDGET_MULTIPLIER = 2


def structured_output_supported(model: str, *, prefer: bool = True) -> bool:
    if not prefer:
        return False
    with _SUPPORT_LOCK:
        return _STRUCTURED_OUTPUT_SUPPORT.get(model, True)


def _reset_capability_cache() -> None:
    with _SUPPORT_LOCK:
        _STRUCTURED_OUTPUT_SUPPORT.clear()


class OpenRouterTransport(BaseTransport):
    name = "openrouter"

    def complete(self, deployment: Deployment, request: CompletionRequest) -> CompletionResult:
        structured = self._supports_structured_output(deployment.model, request)
        body = self._request(deployment, request, structured=structured)
        try:
            return self._result_from(body, deployment)
        except _BudgetExhausted as exhausted:
            budget = request.max_tokens * RETRY_BUDGET_MULTIPLIER
            logger.info(
                "gateway.openrouter.retrying_with_more_room",
                model=deployment.model,
                reasoning_tokens=exhausted.reasoning_tokens,
                was=request.max_tokens,
                now=budget,
            )
            retried = self._request(
                deployment, request, structured=structured, max_tokens=budget
            )
            try:
                return self._result_from(retried, deployment)
            except _BudgetExhausted as exc:
                raise DeploymentFailure(
                    FailureClass.BAD_RESPONSE,
                    f"the model produced no answer within {budget} tokens "
                    f"({exc.reasoning_tokens} spent reasoning). This model may be "
                    "unsuitable for prompts of this size.",
                ) from exc

    def _request(
        self,
        deployment: Deployment,
        request: CompletionRequest,
        *,
        structured: bool,
        max_tokens: int | None = None,
    ) -> dict:
        try:
            return self._post(
                deployment,
                self._payload(
                    deployment, request, structured=structured, max_tokens=max_tokens
                ),
                timeout_s=request.timeout_s,
            )
        except _StructuredOutputRejected:
            with _SUPPORT_LOCK:
                _STRUCTURED_OUTPUT_SUPPORT[deployment.model] = False
            logger.info("gateway.openrouter.no_structured_output", model=deployment.model)
            return self._post(
                deployment,
                self._payload(deployment, request, structured=False, max_tokens=max_tokens),
                timeout_s=request.timeout_s,
            )

    def _supports_structured_output(self, model: str, request: CompletionRequest) -> bool:
        if not request.response_schema or not request.prefer_structured:
            return False
        return structured_output_supported(model)

    def _payload(
        self,
        deployment: Deployment,
        request: CompletionRequest,
        *,
        structured: bool,
        max_tokens: int | None = None,
    ) -> dict:
        system = request.system
        if request.response_schema and not structured:
            system = f"{system}\n\n{schema_instruction(request.response_schema)}"

        budget = max_tokens or request.max_tokens
        payload: dict[str, Any] = {
            "model": deployment.model,
            "max_tokens": budget,
            "temperature": request.temperature,
            "seed": request.seed or None,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": request.user},
            ],
            "usage": {"include": True},
        }
        if request.reasoning_max_tokens:
            payload["reasoning"] = {
                "max_tokens": min(
                    request.reasoning_max_tokens,
                    max(budget - ANSWER_RESERVE_TOKENS, 256),
                )
            }
        if structured and request.response_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "verdict",
                    "strict": True,
                    "schema": request.response_schema,
                },
            }
        return {key: value for key, value in payload.items() if value is not None}

    def _post(self, deployment: Deployment, payload: dict, *, timeout_s: float) -> dict:
        try:
            response = requests.post(
                API_URL,
                headers={
                    "Authorization": f"Bearer {deployment.credential()}",
                    "Content-Type": "application/json",
                    **ATTRIBUTION_HEADERS,
                },
                json=payload,
                timeout=timeout_s,
            )
        except requests.Timeout as exc:
            raise DeploymentFailure(
                FailureClass.TRANSPORT, f"openrouter timed out after {timeout_s}s"
            ) from exc
        except requests.RequestException as exc:
            raise DeploymentFailure(
                FailureClass.TRANSPORT, f"openrouter connection failed: {exc}"
            ) from exc

        if response.status_code == 429:
            retry_after = response.headers.get("retry-after")
            raise DeploymentFailure(
                FailureClass.RATE_LIMIT,
                "openrouter rate limited",
                retry_after=_as_float(retry_after),
                status=429,
            )
        if response.status_code in (401, 403):
            raise DeploymentFailure(
                FailureClass.AUTH,
                f"openrouter refused the credential ({response.status_code})",
                status=response.status_code,
            )
        if response.status_code == 402:
            raise DeploymentFailure(
                FailureClass.AUTH, "openrouter reports insufficient credit", status=402
            )
        if response.status_code >= 500:
            raise DeploymentFailure(
                FailureClass.TRANSPORT,
                f"openrouter {response.status_code}",
                status=response.status_code,
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, "openrouter response was not JSON"
            ) from exc

        if response.status_code == 400:
            text = json.dumps(body).lower()
            if any(marker in text for marker in _NO_STRUCTURED_OUTPUT_MARKERS):
                raise _StructuredOutputRejected()
            if any(marker in text for marker in CONTEXT_LENGTH_MARKERS):
                raise DeploymentFailure(
                    FailureClass.CONTEXT_LENGTH,
                    _error_message(body, response.status_code),
                    status=400,
                )
        if response.status_code >= 400:
            raise DeploymentFailure(
                FailureClass.INVALID_REQUEST,
                _error_message(body, response.status_code),
                status=response.status_code,
            )
        if "error" in body:
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, _error_message(body, response.status_code)
            )

        return body

    def _result_from(self, body: dict, deployment: Deployment) -> CompletionResult:
        choices = body.get("choices") or []
        if not choices:
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, "the response contained no choices"
            )

        choice = choices[0]
        message = choice.get("message") or {}
        content = message.get("content")
        finish = choice.get("finish_reason")

        if finish == "content_filter" or message.get("refusal"):
            raise DeploymentFailure(
                FailureClass.CONTENT_FILTER,
                str(message.get("refusal") or "the model declined the request"),
            )

        if not content:
            usage = body.get("usage") or {}
            reasoning_tokens = (usage.get("completion_tokens_details") or {}).get(
                "reasoning_tokens", 0
            )
            if reasoning_tokens:
                raise _BudgetExhausted(reasoning_tokens)
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, f"empty response (finish_reason={finish!r})"
            )

        usage = body.get("usage") or {}
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)
        return CompletionResult(
            text=content,
            model=str(body.get("model") or deployment.model),
            input_tokens=prompt_tokens,
            output_tokens=completion_tokens,
            tokens_used=int(usage.get("total_tokens") or prompt_tokens + completion_tokens),
            cost_usd=Decimal(str(usage.get("cost") or 0)),
            raw={
                "provider": body.get("provider"),
                "generation_id": body.get("id"),
                "finish_reason": finish,
            },
        )


class _StructuredOutputRejected(Exception):
    pass


class _BudgetExhausted(Exception):
    def __init__(self, reasoning_tokens: int) -> None:
        super().__init__(f"{reasoning_tokens} tokens spent reasoning, none on the answer")
        self.reasoning_tokens = reasoning_tokens


def _as_float(value: str | None) -> float | None:
    try:
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


def _error_message(body: dict, status: int) -> str:
    error = body.get("error")
    if isinstance(error, dict):
        raw = (error.get("metadata") or {}).get("raw")
        return str(error.get("message") or raw or error)[:400]
    return f"HTTP {status}"


__all__ = [
    "ANSWER_RESERVE_TOKENS",
    "API_URL",
    "ATTRIBUTION_HEADERS",
    "OpenRouterTransport",
    "structured_output_supported",
]
