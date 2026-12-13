from __future__ import annotations

import httpx
import pytest

from gradellm.integrations import egress
from gradellm.integrations.providers.delivery import (
    CircuitBreaker,
    Outcome,
    RetryPolicy,
    deliver_with_retry,
)
from gradellm.observability import metrics


def test_egress_denied_increments_metric(settings):
    settings.GRADELLM = {
        **settings.GRADELLM,
        "EGRESS": {"ALLOW_HTTP": False, "ALLOW_PRIVATE": False, "ALLOW_HOSTS": []},
    }
    before = metrics.egress_denied.labels(purpose="probe")._value.get()
    with pytest.raises(egress.EgressRefused):
        egress.check("http://127.0.0.1/secret", purpose="probe")
    after = metrics.egress_denied.labels(purpose="probe")._value.get()
    assert after == before + 1


def test_deliver_with_retry_records_metrics_and_circuit_state():
    policy = RetryPolicy(attempts=2, base_delay=0.0, max_delay=0.0, jitter=False)
    breaker = CircuitBreaker("test_metric_sink:1", threshold=2, cooldown_s=60.0)

    before_ok = metrics.connector_deliveries.labels(
        connector="test_metric_sink", outcome="succeeded"
    )._value.get()
    out = deliver_with_retry(
        lambda attempt: Outcome(ok=True, status=200),
        policy=policy,
        breaker=breaker,
        label="test_metric_sink",
    )
    assert out.ok is True
    after_ok = metrics.connector_deliveries.labels(
        connector="test_metric_sink", outcome="succeeded"
    )._value.get()
    assert after_ok == before_ok + 1

    def fail_op(attempt):
        raise httpx.ConnectError("down")

    deliver_with_retry(fail_op, policy=policy, breaker=breaker, label="test_metric_sink")
    deliver_with_retry(fail_op, policy=policy, breaker=breaker, label="test_metric_sink")
    assert (
        metrics.integration_circuit_open.labels(connector="test_metric_sink")._value.get()
        == 1.0
    )
