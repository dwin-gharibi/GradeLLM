from __future__ import annotations

from time import sleep, time

from django.core.cache import cache
from django.db import connections
from django.utils import timezone
from redis.exceptions import RedisError

from gradellm.analytics.services import tenant_overview

FRESH_SECONDS = 10
MAX_AGE_SECONDS = 30
REFRESH_LEASE_SECONDS = 8


def cached_tenant_overview(tenant) -> dict:
    alias = tenant._state.db or "default"
    if connections[alias].in_atomic_block:
        return tenant_overview(tenant)

    key = (
        f"analytics:overview:v1:{alias}:{tenant.pk}:"
        f"{timezone.get_current_timezone_name()}:{timezone.now().date()}"
    )
    try:
        snapshot = cache.get(key)
        if snapshot and snapshot[0] > time():
            return snapshot[1]

        if not cache.add(f"{key}:refresh", 1, timeout=REFRESH_LEASE_SECONDS):
            if snapshot:
                return snapshot[1]
            for delay in (0.025, 0.05, 0.1, 0.2):
                sleep(delay)
                ready = cache.get(key)
                if ready:
                    return ready[1]
    except (RedisError, OSError):
        return tenant_overview(tenant)

    result = tenant_overview(tenant)
    try:
        publish = cache.set if snapshot else cache.add
        publish(key, (time() + FRESH_SECONDS, result), timeout=MAX_AGE_SECONDS)
    except (RedisError, OSError):
        pass
    return result
