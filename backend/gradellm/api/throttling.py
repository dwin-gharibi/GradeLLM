from __future__ import annotations

import structlog
from rest_framework.settings import api_settings
from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle, UserRateThrottle

logger = structlog.get_logger(__name__)


class FailOpenThrottleMixin:
    def get_ident(self, request) -> str:
        from gradellm.core.requests import client_ip

        return client_ip(request) or super().get_ident(request)

    def get_rate(self) -> str | None:
        scope = getattr(self, "scope", None)
        if not scope:
            return super().get_rate()
        rates = api_settings.DEFAULT_THROTTLE_RATES or {}
        if scope in rates:
            return rates[scope]
        return super().get_rate()

    def allow_request(self, request, view) -> bool:
        try:
            return super().allow_request(request, view)
        except Exception as exc:
            logger.warning(
                "throttle.unenforced",
                throttle=type(self).__name__,
                scope=getattr(self, "scope", ""),
                path=request.path,
                error=f"{type(exc).__name__}: {exc}",
            )
            return True


class ResilientScopedRateThrottle(FailOpenThrottleMixin, ScopedRateThrottle):
    pass


class ResilientAnonRateThrottle(FailOpenThrottleMixin, AnonRateThrottle):
    pass


class ResilientUserRateThrottle(FailOpenThrottleMixin, UserRateThrottle):
    pass


__all__ = [
    "FailOpenThrottleMixin",
    "ResilientAnonRateThrottle",
    "ResilientScopedRateThrottle",
    "ResilientUserRateThrottle",
]
