from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import structlog
from django.core.cache import cache

from gradellm.gateway.config import RoutePolicy
from gradellm.gateway.errors import COUNTS_AGAINST_HEALTH

logger = structlog.get_logger(__name__)

KEY_PREFIX = "gateway:health"

ENTRY_TTL_S = 86_400

ERROR_DETAIL_LIMIT = 240

_LOCAL: dict[str, dict] = {}
_LOCAL_LOCK = threading.RLock()


@dataclass(frozen=True, slots=True)
class DeploymentState:
    failures: tuple[float, ...] = ()
    outcomes: tuple[int, ...] = ()
    latencies_s: tuple[float, ...] = ()
    cooldown_until: float = 0.0
    cooldown_s: float = 0.0
    quarantined_until: float = 0.0
    quarantine_reason: str = ""
    last_error: dict = field(default_factory=dict)

    def in_cooldown(self, now: float) -> bool:
        return self.cooldown_until > now

    def quarantined(self, now: float) -> bool:
        return self.quarantined_until > now

    def success_rate(self) -> float | None:
        if not self.outcomes:
            return None
        return sum(self.outcomes) / len(self.outcomes)

    def p95_latency_s(self) -> float | None:
        if not self.latencies_s:
            return None
        ordered = sorted(self.latencies_s)
        rank = max(1, math.ceil(0.95 * len(ordered)))
        return ordered[rank - 1]


class HealthStore:
    def __init__(self, *, clock=time.time, prefix: str = KEY_PREFIX) -> None:
        self._clock = clock
        self._prefix = prefix

    def now(self) -> float:
        return self._clock()

    def _key(self, label: str) -> str:
        return f"{self._prefix}:{label}"

    def _read(self, key: str) -> dict:
        try:
            stored = cache.get(key)
        except Exception:
            logger.warning("gateway.state.cache_unavailable", key=key, operation="read")
            with _LOCAL_LOCK:
                return dict(_LOCAL.get(key) or {})
        return dict(stored or {})

    def _write(self, key: str, value: dict) -> None:
        try:
            cache.set(key, value, timeout=ENTRY_TTL_S)
        except Exception:
            logger.warning("gateway.state.cache_unavailable", key=key, operation="write")
            with _LOCAL_LOCK:
                _LOCAL[key] = value

    def _delete(self, key: str) -> None:
        try:
            cache.delete(key)
        except Exception:
            with _LOCAL_LOCK:
                _LOCAL.pop(key, None)

    def snapshot(self, label: str) -> DeploymentState:
        stored = self._read(self._key(label))
        return DeploymentState(
            failures=tuple(stored.get("failures") or ()),
            outcomes=tuple(stored.get("outcomes") or ()),
            latencies_s=tuple(stored.get("latencies_s") or ()),
            cooldown_until=float(stored.get("cooldown_until") or 0.0),
            cooldown_s=float(stored.get("cooldown_s") or 0.0),
            quarantined_until=float(stored.get("quarantined_until") or 0.0),
            quarantine_reason=str(stored.get("quarantine_reason") or ""),
            last_error=dict(stored.get("last_error") or {}),
        )

    def record_success(self, label: str, latency_s: float, *, policy: RoutePolicy) -> None:
        key = self._key(label)
        stored = self._read(key)
        window = max(1, policy.sample_window)
        stored["latencies_s"] = _appended(
            stored.get("latencies_s"), round(latency_s, 4), window
        )
        stored["outcomes"] = _appended(stored.get("outcomes"), 1, window)
        stored["failures"] = []
        stored["cooldown_until"] = 0.0
        stored["cooldown_s"] = 0.0
        stored["quarantined_until"] = 0.0
        stored["quarantine_reason"] = ""
        self._write(key, stored)
        self._release_probe(label)

    def record_failure(
        self,
        label: str,
        *,
        failure: str,
        detail: str,
        latency_s: float = 0.0,
        policy: RoutePolicy,
    ) -> float:
        key = self._key(label)
        stored = self._read(key)
        now = self._clock()
        stored["last_error"] = {
            "class": failure,
            "message": detail[:ERROR_DETAIL_LIMIT],
            "at": now,
        }

        if failure not in COUNTS_AGAINST_HEALTH:
            self._write(key, stored)
            return 0.0

        window = max(1, policy.sample_window)
        stored["outcomes"] = _appended(stored.get("outcomes"), 0, window)
        if latency_s > 0:
            stored["latencies_s"] = _appended(
                stored.get("latencies_s"), round(latency_s, 4), window
            )

        recent = [
            timestamp
            for timestamp in (stored.get("failures") or [])
            if now - float(timestamp) <= policy.cooldown_window_s
        ]
        recent.append(now)
        stored["failures"] = recent[-max(policy.cooldown_failures * 2, 8) :]

        previous = float(stored.get("cooldown_s") or 0.0)
        tripped = len(recent) >= policy.cooldown_failures
        if not tripped and not previous:
            self._write(key, stored)
            return 0.0

        cooldown = min(
            policy.max_cooldown_s, previous * 2 if previous else float(policy.cooldown_s)
        )
        stored["cooldown_s"] = cooldown
        stored["cooldown_until"] = now + cooldown
        stored["failures"] = []
        self._write(key, stored)
        logger.warning(
            "gateway.cooldown_entered",
            deployment=label,
            failure=failure,
            cooldown_s=round(cooldown, 1),
        )
        return cooldown

    def quarantine(self, label: str, *, reason: str, seconds: float, detail: str = "") -> None:
        key = self._key(label)
        stored = self._read(key)
        now = self._clock()
        stored["quarantined_until"] = now + seconds
        stored["quarantine_reason"] = reason
        stored["last_error"] = {
            "class": reason,
            "message": detail[:ERROR_DETAIL_LIMIT],
            "at": now,
        }
        self._write(key, stored)
        logger.warning("gateway.deployment_quarantined", deployment=label, reason=reason)

    def clear(self, label: str) -> None:
        self._delete(self._key(label))
        self._release_probe(label)

    def claim_probe(self, label: str, *, ttl_s: float) -> bool:
        try:
            return bool(cache.add(self._probe_key(label), 1, timeout=int(max(1.0, ttl_s))))
        except Exception:
            return True

    def _release_probe(self, label: str) -> None:
        try:
            cache.delete(self._probe_key(label))
        except Exception:
            with _LOCAL_LOCK:
                _LOCAL.pop(self._probe_key(label), None)

    def _probe_key(self, label: str) -> str:
        return f"{self._prefix}:probe:{label}"

    def next_index(self, group: str, count: int) -> int:
        if count <= 1:
            return 0
        key = f"{self._prefix}:rr:{group}"
        try:
            cache.add(key, 0, timeout=ENTRY_TTL_S)
            return (int(cache.incr(key)) - 1) % count
        except Exception:
            with _LOCAL_LOCK:
                value = int(_LOCAL.get(key, {}).get("value", 0)) + 1
                _LOCAL[key] = {"value": value}
            return (value - 1) % count


def _appended(values, item, window: int) -> list:
    kept = list(values or [])
    kept.append(item)
    return kept[-window:]


def reset_local_state() -> None:
    with _LOCAL_LOCK:
        _LOCAL.clear()


__all__ = ["DeploymentState", "HealthStore", "reset_local_state"]
