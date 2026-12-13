from __future__ import annotations

from datetime import UTC, datetime

import structlog
from django.conf import settings
from django.core.cache import cache as default_cache

from gradellm.core.hashing import canonical_json
from gradellm.llmcache.base import ModelCall, ModelCompletion, cache_key
from gradellm.observability import metrics

logger = structlog.get_logger(__name__)

DEFAULT_TTL_S = 7 * 24 * 3600

DEFAULT_MAX_ENTRY_BYTES = 128 * 1024


class ResponseCache:
    def __init__(
        self,
        *,
        cache=None,
        enabled: bool | None = None,
        ttl_s: int | None = None,
        max_entry_bytes: int | None = None,
    ) -> None:
        options = getattr(settings, "GRADELLM", {})
        self.cache = cache if cache is not None else default_cache
        self.enabled = (
            bool(options.get("ENABLE_MODEL_CACHE", True)) if enabled is None else enabled
        )
        self.ttl_s = int(
            options.get("MODEL_CACHE_TTL_S", DEFAULT_TTL_S) if ttl_s is None else ttl_s
        )
        self.max_entry_bytes = int(
            options.get("MODEL_CACHE_MAX_ENTRY_BYTES", DEFAULT_MAX_ENTRY_BYTES)
            if max_entry_bytes is None
            else max_entry_bytes
        )

    def get(self, call: ModelCall) -> ModelCompletion | None:
        if not self.enabled:
            metrics.model_cache_lookups.labels(result="disabled").inc()
            return None

        key = cache_key(call)
        if key is None:
            metrics.model_cache_lookups.labels(result="unkeyable").inc()
            return None

        try:
            entry = self.cache.get(key)
        except Exception as exc:
            metrics.model_cache_lookups.labels(result="error").inc()
            logger.warning("modelcache.unavailable", operation="get", error=str(exc))
            return None

        if not isinstance(entry, dict):
            metrics.model_cache_lookups.labels(result="miss").inc()
            return None

        completion = ModelCompletion.from_entry(entry)
        metrics.model_cache_lookups.labels(result="hit").inc()
        metrics.model_cache_cost_saved.labels(judge=call.provider).inc(
            float(completion.original_cost_usd)
        )
        logger.info(
            "modelcache.hit",
            judge=call.provider,
            model=call.model,
            criterion=call.criterion_key,
            produced_at=completion.produced_at,
        )
        return completion

    def set(self, call: ModelCall, completion: ModelCompletion) -> bool:
        if not self.enabled or completion.from_cache or completion.is_empty:
            return False

        key = cache_key(call)
        if key is None:
            return False

        entry = completion.to_entry()
        entry["produced_at"] = completion.produced_at or datetime.now(UTC).isoformat()

        size = len(canonical_json(entry).encode("utf-8"))
        if size > self.max_entry_bytes:
            logger.info(
                "modelcache.too_large",
                judge=call.provider,
                bytes=size,
                limit=self.max_entry_bytes,
            )
            return False

        try:
            self.cache.set(key, entry, timeout=self.ttl_s)
        except Exception as exc:
            logger.warning("modelcache.unavailable", operation="set", error=str(exc))
            return False
        return True


__all__ = ["DEFAULT_MAX_ENTRY_BYTES", "DEFAULT_TTL_S", "ResponseCache"]
