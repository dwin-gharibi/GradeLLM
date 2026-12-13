from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx
import structlog
from django.core.cache import cache

logger = structlog.get_logger(__name__)

RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 507, 522, 524})

DEFAULT_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 0.5
DEFAULT_MAX_DELAY = 8.0
DEFAULT_JITTER = True

RETRY_AFTER_CEILING_S = 30.0


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    attempts: int = DEFAULT_ATTEMPTS
    base_delay: float = DEFAULT_BASE_DELAY
    max_delay: float = DEFAULT_MAX_DELAY
    jitter: bool = DEFAULT_JITTER

    @classmethod
    def from_config(cls, config: dict) -> RetryPolicy:
        return cls(
            attempts=max(1, int(config.get("retry_attempts", DEFAULT_ATTEMPTS))),
            base_delay=max(0.0, float(config.get("retry_base_delay", DEFAULT_BASE_DELAY))),
            max_delay=max(0.0, float(config.get("retry_max_delay", DEFAULT_MAX_DELAY))),
            jitter=bool(config.get("retry_jitter", DEFAULT_JITTER)),
        )

    def backoff(self, attempt: int) -> float:
        window = min(self.max_delay, self.base_delay * (2 ** max(0, attempt - 1)))
        if not self.jitter:
            return window
        return random.uniform(0, window)


@dataclass(slots=True)
class Outcome:
    ok: bool
    detail: str = ""
    external_id: str = ""
    status: int | None = None
    retry_after: float | None = None
    retryable: bool = False


def outcome_from_response(
    response: httpx.Response, *, external_id: str = "", ok: bool | None = None
) -> Outcome:
    succeeded = (response.status_code < 400) if ok is None else ok
    if succeeded:
        return Outcome(ok=True, external_id=external_id, status=response.status_code)

    retry_after = None
    header = response.headers.get("Retry-After")
    if header:
        try:
            retry_after = min(float(header), RETRY_AFTER_CEILING_S)
        except ValueError:
            retry_after = None

    return Outcome(
        ok=False,
        detail=response.text[:500],
        status=response.status_code,
        retry_after=retry_after,
        retryable=response.status_code in RETRYABLE_STATUS,
    )


class CircuitBreaker:
    threshold = 5
    cooldown_s = 60.0
    max_cooldown_s = 900.0

    def __init__(
        self,
        key: str,
        *,
        threshold: int | None = None,
        cooldown_s: float | None = None,
        max_cooldown_s: float | None = None,
    ) -> None:
        self.key = f"integrations:circuit:{key}"
        self.probe_key = f"{self.key}:probe"
        self.threshold = threshold or self.threshold
        self.cooldown_s = cooldown_s or self.cooldown_s
        self.max_cooldown_s = max_cooldown_s or self.max_cooldown_s

    @classmethod
    def for_connection(cls, connection) -> CircuitBreaker:
        config = connection.config or {}
        return cls(
            f"{connection.connector}:{connection.id}",
            threshold=int(config.get("circuit_threshold", cls.threshold)),
            cooldown_s=float(config.get("circuit_cooldown_s", cls.cooldown_s)),
            max_cooldown_s=float(config.get("circuit_max_cooldown_s", cls.max_cooldown_s)),
        )

    def _read(self) -> dict:
        try:
            return cache.get(self.key) or {}
        except Exception:
            logger.warning("circuit.cache_unavailable", key=self.key)
            return {}

    def _write(self, state: dict) -> None:
        try:
            cache.set(self.key, state, timeout=int(self.max_cooldown_s * 4))
        except Exception:
            logger.warning("circuit.cache_unavailable", key=self.key)

    def state(self) -> str:
        stored = self._read()
        opened_at = stored.get("opened_at")
        if not opened_at:
            return "closed"
        if time.time() >= opened_at + stored.get("cooldown", self.cooldown_s):
            return "half-open"
        return "open"

    def allow(self) -> bool:
        state = self.state()
        if state == "closed":
            return True
        if state == "open":
            return False
        try:
            return bool(cache.add(self.probe_key, 1, timeout=int(self.cooldown_s)))
        except Exception:
            return True

    def retry_after(self) -> float:
        stored = self._read()
        opened_at = stored.get("opened_at")
        if not opened_at:
            return 0.0
        return max(0.0, opened_at + stored.get("cooldown", self.cooldown_s) - time.time())

    def record_success(self) -> None:
        from gradellm.observability import metrics

        metrics.integration_circuit_open.labels(
            connector=self.key.removeprefix("integrations:circuit:").split(":", 1)[0]
        ).set(0)
        try:
            cache.delete(self.key)
            cache.delete(self.probe_key)
        except Exception:
            logger.warning("circuit.cache_unavailable", key=self.key)

    def record_failure(self) -> None:
        from gradellm.observability import metrics

        stored = self._read()
        failures = int(stored.get("failures", 0)) + 1
        if failures < self.threshold and not stored.get("opened_at"):
            self._write({"failures": failures})
            return

        previous = float(stored.get("cooldown", 0.0))
        cooldown = min(self.max_cooldown_s, previous * 2 if previous else self.cooldown_s)
        self._write({"failures": failures, "opened_at": time.time(), "cooldown": cooldown})
        metrics.integration_circuit_open.labels(
            connector=self.key.removeprefix("integrations:circuit:").split(":", 1)[0]
        ).set(1)
        logger.warning("circuit.opened", key=self.key, failures=failures, cooldown=cooldown)


def deliver_with_retry(
    operation: Callable[[int], Outcome],
    *,
    policy: RetryPolicy,
    breaker: CircuitBreaker | None = None,
    label: str = "",
) -> Outcome:
    from gradellm.observability import metrics

    connector_label = label or "sink"
    started = time.perf_counter()
    if breaker is not None and not breaker.allow():
        wait = breaker.retry_after()
        metrics.connector_deliveries.labels(
            connector=connector_label, outcome="circuit_open"
        ).inc()
        return Outcome(
            ok=False,
            detail=f"circuit open for {connector_label}, retry in {wait:.0f}s",
            retryable=True,
        )

    outcome = Outcome(ok=False, detail="no attempt was made")
    for attempt in range(1, policy.attempts + 1):
        try:
            outcome = operation(attempt)
        except httpx.HTTPError as exc:
            outcome = Outcome(
                ok=False, detail=f"{type(exc).__name__}: {exc}"[:500], retryable=True
            )

        if outcome.ok:
            if breaker is not None:
                breaker.record_success()
            metrics.connector_deliveries.labels(
                connector=connector_label, outcome="succeeded"
            ).inc()
            metrics.connector_delivery_latency.labels(connector=connector_label).observe(
                time.perf_counter() - started
            )
            return outcome

        if not outcome.retryable or attempt == policy.attempts:
            break

        delay = (
            outcome.retry_after if outcome.retry_after is not None else policy.backoff(attempt)
        )
        logger.info(
            "delivery.retrying",
            sink=label,
            attempt=attempt,
            status=outcome.status,
            delay=round(delay, 3),
        )
        if delay > 0:
            time.sleep(delay)

    if breaker is not None:
        breaker.record_failure()
    metrics.connector_deliveries.labels(connector=connector_label, outcome="failed").inc()
    metrics.connector_delivery_latency.labels(connector=connector_label).observe(
        time.perf_counter() - started
    )
    return outcome


__all__ = [
    "DEFAULT_ATTEMPTS",
    "DEFAULT_BASE_DELAY",
    "DEFAULT_MAX_DELAY",
    "RETRYABLE_STATUS",
    "CircuitBreaker",
    "Outcome",
    "RetryPolicy",
    "deliver_with_retry",
    "outcome_from_response",
]
