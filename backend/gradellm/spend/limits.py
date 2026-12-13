from __future__ import annotations

import os
import time
from dataclasses import dataclass

import structlog
from django.conf import settings

logger = structlog.get_logger(__name__)

WINDOW_S = 60

CONNECT_TIMEOUT_S = 0.5
SOCKET_TIMEOUT_S = 0.5

KEY_PREFIX = "gradellm:spend:rate"

_ADMIT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local limit = tonumber(ARGV[4])
local consume = tonumber(ARGV[5])

local elapsed = now % window
local carry = 1 - (elapsed / window)
local previous = tonumber(redis.call('GET', KEYS[2]) or '0')
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
local used = previous * carry + current

if limit >= 0 then
  if consume == 1 then
    if used + cost > limit then
      return {0, math.floor(used + 0.5)}
    end
  elseif used >= limit then
    return {0, math.floor(used + 0.5)}
  end
end

if consume == 1 and cost ~= 0 then
  redis.call('INCRBY', KEYS[1], cost)
  redis.call('EXPIRE', KEYS[1], window * 2)
end

return {1, math.floor(used + cost + 0.5)}
"""


@dataclass(slots=True)
class LimitDecision:
    allowed: bool
    observed: int = 0
    limit: int | None = None
    retry_after: int | None = None
    degraded: bool = False


def redis_url() -> str:
    explicit = os.environ.get("REDIS_URL")
    if explicit:
        return explicit
    location = (settings.CACHES.get("default") or {}).get("LOCATION")
    if isinstance(location, str) and location.startswith(("redis://", "rediss://", "unix://")):
        return location
    return settings.CELERY_BROKER_URL


class RateLimiter:
    def __init__(self, *, url: str | None = None, client=None) -> None:
        self._url = url or redis_url()
        self._client = client
        self._script = None

    @property
    def client(self):
        if self._client is None:
            import redis

            self._client = redis.Redis.from_url(
                self._url,
                socket_connect_timeout=CONNECT_TIMEOUT_S,
                socket_timeout=SOCKET_TIMEOUT_S,
            )
        return self._client

    def _buckets(self, key: str, now: float) -> tuple[str, str]:
        index = int(now // WINDOW_S)
        return f"{KEY_PREFIX}:{key}:{index}", f"{KEY_PREFIX}:{key}:{index - 1}"

    def _admit(self, key: str, *, cost: int, limit: int | None, consume: bool) -> LimitDecision:
        now = time.time()
        current, previous = self._buckets(key, now)
        ceiling = -1 if limit is None else int(limit)

        try:
            if self._script is None:
                self._script = self.client.register_script(_ADMIT)
            allowed, observed = self._script(
                keys=[current, previous],
                args=[now, WINDOW_S, int(cost), ceiling, 1 if consume else 0],
            )
        except Exception:
            logger.warning("spend.rate_limiter_unavailable", key=key)
            return LimitDecision(allowed=True, limit=limit, degraded=True)

        return LimitDecision(
            allowed=bool(allowed),
            observed=int(observed),
            limit=limit,
            retry_after=None if allowed else self.retry_after(now),
        )

    @staticmethod
    def retry_after(now: float | None = None) -> int:
        return max(1, WINDOW_S - int((now or time.time()) % WINDOW_S))

    def reserve(self, key: str, *, limit: int | None, cost: int = 1) -> LimitDecision:
        return self._admit(key, cost=cost, limit=limit, consume=True)

    def peek(self, key: str, *, limit: int | None) -> LimitDecision:
        return self._admit(key, cost=0, limit=limit, consume=False)

    def record(self, key: str, *, amount: int) -> LimitDecision:
        if amount <= 0:
            return LimitDecision(allowed=True)
        return self._admit(key, cost=amount, limit=None, consume=True)

    def release(self, key: str, *, amount: int) -> None:
        if amount <= 0:
            return
        self._admit(key, cost=-amount, limit=None, consume=True)

    def peek_all(self, key: str) -> int:
        return self.peek(key, limit=None).observed


_default: RateLimiter | None = None


def limiter() -> RateLimiter:
    global _default
    if _default is None:
        _default = RateLimiter()
    return _default
