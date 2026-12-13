from __future__ import annotations

import pytest
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from gradellm.api.throttling import (
    ResilientAnonRateThrottle,
    ResilientScopedRateThrottle,
)

pytestmark = pytest.mark.django_db


class Unreachable:
    def get(self, *args, **kwargs):
        raise ConnectionError("Error 111 connecting to localhost:6379. Connection refused.")

    def set(self, *args, **kwargs):
        raise ConnectionError("Error 111 connecting to localhost:6379. Connection refused.")


class Probe(APIView):
    throttle_scope = "judge"


def test_a_dead_cache_lets_the_request_through_rather_than_failing_it(rf, monkeypatch, caplog):
    throttle = ResilientScopedRateThrottle()
    monkeypatch.setattr(type(throttle), "cache", Unreachable(), raising=False)
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "judge", "1/hour")

    request = rf.post("/api/v1/judge/")
    request.user = None

    assert throttle.allow_request(request, Probe()) is True


def test_signing_up_still_works_when_the_cache_is_gone(rf, monkeypatch, caplog):
    import logging

    from gradellm.tenancy.onboarding import SignUpThrottle

    assert issubclass(SignUpThrottle, ResilientAnonRateThrottle)

    throttle = SignUpThrottle()
    monkeypatch.setattr(type(throttle), "cache", Unreachable(), raising=False)

    request = rf.post("/api/v1/auth/signup/")
    request.user = None

    with caplog.at_level(logging.WARNING):
        assert throttle.allow_request(request, APIView()) is True

    assert any("throttle.unenforced" in record.getMessage() for record in caplog.records)


def test_a_healthy_cache_still_throttles(rf, monkeypatch):
    from django.core.cache import cache

    cache.clear()
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "judge", "1/hour")

    request = rf.post("/api/v1/judge/")
    request.user = None
    view = Probe()

    assert ResilientScopedRateThrottle().allow_request(request, view) is True
    assert ResilientScopedRateThrottle().allow_request(request, view) is False
