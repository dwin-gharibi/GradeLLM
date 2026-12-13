from __future__ import annotations

import time
from dataclasses import dataclass

import structlog
from django.core.cache import cache

logger = structlog.get_logger(__name__)

DEFAULT_LIMIT_PER_MINUTE = 600


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    limit: int
    remaining: int
    retry_after: int = 0


def limit_for(connection) -> int:
    configured = (connection.config or {}).get("webhook_rate_limit")
    try:
        return max(1, int(configured)) if configured else DEFAULT_LIMIT_PER_MINUTE
    except (TypeError, ValueError):
        return DEFAULT_LIMIT_PER_MINUTE


def check(connection) -> Decision:
    limit = limit_for(connection)
    window = int(time.time() // 60)
    key = f"webhook:rate:{connection.id}:{window}"

    try:
        cache.add(key, 0, timeout=120)
        used = cache.incr(key)
    except Exception:
        logger.warning("webhook.ratelimit_unavailable", connection=str(connection.id))
        return Decision(allowed=True, limit=limit, remaining=limit)

    if used > limit:
        return Decision(
            allowed=False,
            limit=limit,
            remaining=0,
            retry_after=60 - int(time.time() % 60),
        )
    return Decision(allowed=True, limit=limit, remaining=max(0, limit - used))


__all__ = ["DEFAULT_LIMIT_PER_MINUTE", "Decision", "check", "limit_for"]
