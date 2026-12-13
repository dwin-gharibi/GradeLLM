from __future__ import annotations

import structlog
from django.conf import settings

from gradellm.observability import metrics
from gradellm.observability.callbacks import (
    CACHE_HIT,
    BaseCallback,
    ModelCallEvent,
    register_callback,
)

logger = structlog.get_logger(__name__)

WEBHOOK_TIMEOUT_S = 3.0
WEBHOOK_ATTEMPTS = 2


@register_callback
class StructlogCallback(BaseCallback):
    name = "structlog"
    description = "Logs every model call through the platform's structured logger."

    def on_model_call(self, event: ModelCallEvent) -> None:
        payload = event.payload()
        request = payload.pop("request", {})
        payload.pop("response", None)
        logger.info(
            "model.call",
            **payload,
            temperature=request.get("temperature"),
            response_format=request.get("response_format"),
            prompt_sha=request.get("user_prompt_sha"),
        )


@register_callback
class PrometheusCallback(BaseCallback):
    name = "prometheus"
    description = "Exports model-call counters, latency and cost to Prometheus."

    def on_model_call(self, event: ModelCallEvent) -> None:
        judge = event.call.provider or "unknown"
        metrics.model_calls.labels(judge=judge, outcome=event.outcome).inc()
        metrics.model_call_latency.labels(judge=judge).observe(event.latency_ms / 1000.0)
        if event.outcome != CACHE_HIT:
            metrics.model_call_cost.labels(judge=judge).inc(float(event.cost_usd))
            metrics.model_call_tokens.labels(judge=judge).inc(event.tokens_used)


@register_callback
class WebhookCallback(BaseCallback):
    name = "webhook"
    description = "Posts a redacted JSON record of each model call to a configured URL."

    @property
    def url(self) -> str:
        return str(getattr(settings, "GRADELLM", {}).get("CALLBACK_WEBHOOK_URL") or "")

    @property
    def timeout_s(self) -> float:
        return float(
            getattr(settings, "GRADELLM", {}).get(
                "CALLBACK_WEBHOOK_TIMEOUT_S", WEBHOOK_TIMEOUT_S
            )
        )

    def is_available(self) -> bool:
        return bool(self.url)

    def build_payload(self, event: ModelCallEvent) -> dict:
        return {"type": "model.call", **event.payload()}

    def on_model_call(self, event: ModelCallEvent) -> None:
        import httpx

        from gradellm.integrations.providers.delivery import (
            CircuitBreaker,
            RetryPolicy,
            deliver_with_retry,
            outcome_from_response,
        )

        url = self.url
        if not url:
            return

        body = self.build_payload(event)
        timeout = httpx.Timeout(self.timeout_s, connect=self.timeout_s)

        def attempt(_attempt: int):
            with httpx.Client(timeout=timeout) as client:
                return outcome_from_response(client.post(url, json=body))

        outcome = deliver_with_retry(
            attempt,
            policy=RetryPolicy(attempts=WEBHOOK_ATTEMPTS, base_delay=0.25, max_delay=1.0),
            breaker=CircuitBreaker(f"callback:webhook:{event.call.provider}"),
            label="model-call webhook",
        )
        if not outcome.ok:
            logger.warning(
                "callback.webhook_failed", status=outcome.status, detail=outcome.detail[:200]
            )


__all__ = ["PrometheusCallback", "StructlogCallback", "WebhookCallback"]
