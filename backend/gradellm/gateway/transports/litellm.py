from __future__ import annotations

import os
from decimal import Decimal

import httpx

from gradellm.gateway.completion import CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment
from gradellm.gateway.errors import DeploymentFailure, FailureClass
from gradellm.gateway.transports.base import BaseTransport, schema_instruction


class LiteLLMTransport(BaseTransport):
    name = "litellm"

    def has_credential(self, deployment: Deployment) -> bool:
        return bool(os.environ.get("LITELLM_BASE_URL") and deployment.has_credential())

    def complete(self, deployment: Deployment, request: CompletionRequest) -> CompletionResult:
        base = os.environ.get("LITELLM_BASE_URL", "").rstrip("/")
        if not base or not deployment.credential():
            raise DeploymentFailure(
                FailureClass.AUTH, "LiteLLM Proxy URL and credential are required"
            )
        system = request.system
        if request.response_schema:
            system += "\n\n" + schema_instruction(request.response_schema)
        content = request.user
        if request.media:
            content = [{"type": "text", "text": request.user}]
            for media in request.media:
                content.extend(media.content_parts())
        payload = {
            "model": deployment.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.response_schema and request.prefer_structured:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "verdict",
                    "strict": True,
                    "schema": request.response_schema,
                },
            }
        if request.seed is not None:
            payload["seed"] = request.seed

        def send():
            return httpx.post(
                base + "/chat/completions",
                headers={"Authorization": f"Bearer {deployment.credential()}"},
                json=payload,
                timeout=request.timeout_s,
                follow_redirects=False,
            )

        try:
            response = send()
            if response.status_code in {400, 404} and "response_format" in payload:
                detail = response.text.lower()
                if any(
                    marker in detail
                    for marker in (
                        "response_format",
                        "json_schema",
                        "structured output",
                        "support the requested parameters",
                    )
                ):
                    del payload["response_format"]
                    response = send()
        except httpx.HTTPError as exc:
            raise DeploymentFailure(
                FailureClass.TRANSPORT, "LiteLLM Proxy could not be reached"
            ) from exc

        if response.status_code != 200:
            status = response.status_code
            failure = {
                401: FailureClass.AUTH,
                403: FailureClass.AUTH,
                429: FailureClass.RATE_LIMIT,
            }.get(
                status,
                FailureClass.TRANSPORT if status >= 500 else FailureClass.INVALID_REQUEST,
            )
            if status == 402:
                raise DeploymentFailure(
                    FailureClass.INVALID_REQUEST,
                    "The model provider requires additional balance for this request. For recordings, choose a local sample or supply a transcript.",
                    status=status,
                )
            retry = response.headers.get("retry-after", "")
            raise DeploymentFailure(
                failure,
                f"LiteLLM Proxy returned HTTP {status}",
                status=status,
                retry_after=float(retry) if retry.isdigit() else None,
            )
        try:
            body = response.json()
            choice = body["choices"][0]
            message = choice["message"]
            if choice.get("finish_reason") == "content_filter" or message.get("refusal"):
                raise DeploymentFailure(
                    FailureClass.CONTENT_FILTER, "LiteLLM model declined the request"
                )
            text = message["content"]
            if not isinstance(text, str) or not text.strip():
                raise ValueError("empty verdict")
            usage = body.get("usage") or {}
            cost = Decimal(
                str(response.headers.get("x-litellm-response-cost") or usage.get("cost") or "0")
            )
            if not cost.is_finite() or cost < 0:
                raise ValueError("invalid cost")
            return CompletionResult(
                text=text,
                model=body.get("model") or deployment.model,
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
                tokens_used=int(usage.get("total_tokens") or 0),
                cost_usd=cost,
                raw={
                    "provider": "litellm",
                    "generation_id": body.get("id"),
                    "finish_reason": choice.get("finish_reason"),
                },
            )
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            raise DeploymentFailure(
                FailureClass.BAD_RESPONSE, "LiteLLM Proxy returned an invalid completion"
            ) from exc
