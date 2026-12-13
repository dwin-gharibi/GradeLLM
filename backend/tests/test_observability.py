from __future__ import annotations

import pytest
from prometheus_client import CollectorRegistry, generate_latest
from rest_framework.test import APIClient

from gradellm.core.enums import EvidenceKind, Modality
from gradellm.evaluation.orchestrator import _escalation_bucket
from gradellm.observability import metrics
from gradellm.observability.middleware import ObservabilityMiddleware

pytestmark = pytest.mark.django_db


def _scrape() -> str:
    return generate_latest(metrics.build_registry()).decode()


def test_no_metric_is_labelled_by_anything_unbounded():
    forbidden = {"tenant", "learner", "run", "run_id", "submission", "user", "path"}

    collectors = [
        value
        for value in vars(metrics).values()
        if hasattr(value, "_labelnames") and hasattr(value, "_name")
    ]
    assert collectors, "expected to find metric definitions"

    for collector in collectors:
        offending = forbidden.intersection(collector._labelnames)
        assert not offending, f"{collector._name} is labelled by {offending}"


def test_http_metrics_use_the_route_pattern_not_the_resolved_path(rf):
    request = rf.get("/api/v1/runs/8b1f0f9e-0000-0000-0000-000000000000/")

    assert ObservabilityMiddleware._route(request) == "<unmatched>"


def test_escalation_reasons_are_bucketed_before_becoming_labels():
    assert _escalation_bucket("low confidence (0.62)") == "low_confidence"
    assert _escalation_bucket("judges disagree (spread 0.31)") == "judge_disagreement"
    assert (
        _escalation_bucket(
            "no execution evidence was produced, and this criterion weights it at 55%"
        )
        == "missing_execution_evidence"
    )
    assert _escalation_bucket("something nobody anticipated") == "other"


def test_metrics_endpoint_serves_prometheus_exposition():
    response = APIClient().get("/api/v1/metrics")

    assert response.status_code == 200
    assert "text/plain" in response["Content-Type"]
    body = response.content.decode()
    assert "gradellm_http_requests_total" in body


def test_metrics_are_reachable_without_a_credential():
    assert APIClient().get("/api/v1/metrics").status_code == 200


def test_a_broken_broker_does_not_break_the_scrape(monkeypatch):
    import redis

    def explode(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(redis.Redis, "from_url", explode)

    assert metrics.observe_queue_depths() == {}
    assert APIClient().get("/api/v1/metrics").status_code == 200


def test_every_response_carries_a_request_id():
    response = APIClient().get("/api/v1/health/live/")

    assert response["X-Request-ID"]
    assert len(response["X-Request-ID"]) == 32


def test_an_upstream_request_id_is_adopted_rather_than_replaced():
    response = APIClient().get(
        "/api/v1/health/live/", headers={"x-request-id": "abc123-from-the-edge"}
    )

    assert response["X-Request-ID"] == "abc123-from-the-edge"


def test_log_context_is_bound_and_released():
    import structlog

    from gradellm.observability import logging as obs_logging

    obs_logging.clear()
    with obs_logging.context(run_id="r1", tenant="demo"):
        assert structlog.contextvars.get_contextvars()["run_id"] == "r1"
    assert "run_id" not in structlog.contextvars.get_contextvars()


def test_a_run_records_its_outcome_confidence_and_evidence(submission, rubric):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    before = _scrape()
    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    after = _scrape()

    assert run.grade is not None
    assert 'gradellm_runs_total{status="completed"}' in after
    assert "gradellm_run_confidence_count" in after
    assert f'gradellm_evidence_written_total{{modality="{Modality.STATIC}"}}' in after
    assert 'gradellm_step_cache_lookups_total{result="miss"' in after
    assert before != after


def test_step_outcomes_separate_a_crash_from_a_provider_outage(submission, rubric, monkeypatch):
    from gradellm.core.exceptions import ProviderUnavailable
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.workers.base import worker_registry

    worker = worker_registry.get("code.metrics")
    monkeypatch.setattr(
        worker,
        "run",
        lambda ctx, evidence: (_ for _ in ()).throw(ProviderUnavailable("upstream")),
    )

    run_evaluation(create_run(submission=submission, rubric=rubric, options={"no_cache": True}))

    assert 'outcome="unavailable"' in _scrape()


def test_evidence_kinds_do_not_become_metric_labels():
    assert metrics.evidence_written._labelnames == ("modality",)
    assert EvidenceKind.METRIC not in metrics.evidence_written._labelnames


def test_a_registry_is_returned_even_without_multiprocess_configured(monkeypatch):
    monkeypatch.delenv("PROMETHEUS_MULTIPROC_DIR", raising=False)
    assert isinstance(metrics.build_registry(), CollectorRegistry)


def test_production_lines_are_parseable_json(capsys):
    import json
    import logging as stdlib_logging

    from gradellm.observability import logging as obs_logging

    obs_logging.configure(json_logs=True, level="INFO")
    try:
        with obs_logging.context(run_id="r-42"):
            stdlib_logging.getLogger("third.party").warning("an outside library logs")
        captured = capsys.readouterr().err.strip().splitlines()[-1]
        record = json.loads(captured)
    finally:
        obs_logging.configure(json_logs=False, level="INFO")

    assert record["event"] == "an outside library logs"
    assert record["run_id"] == "r-42"
    assert record["logger"] == "third.party"
    assert record["level"] == "warning"


def test_reconfiguring_does_not_duplicate_every_line(capsys):
    import logging as stdlib_logging

    from gradellm.observability import logging as obs_logging

    obs_logging.configure(json_logs=True, level="INFO")
    obs_logging.configure(json_logs=True, level="INFO")
    try:
        stdlib_logging.getLogger("dupe.check").warning("once")
        lines = [
            line
            for line in capsys.readouterr().err.strip().splitlines()
            if "dupe.check" in line
        ]
    finally:
        obs_logging.configure(json_logs=False, level="INFO")

    assert len(lines) == 1


@pytest.mark.parametrize("prefix", ["boards", "participants", "exports/download"])
def test_application_logs_hide_public_link_tokens(prefix):
    from gradellm.observability.logging import _redact_shared_urls

    path = f"/api/v1/{prefix}/temporary-fixture/"
    event = {"path": path, "event": f"Not Found: {path}", "exception": f"GET {path}"}
    result = _redact_shared_urls(None, "warning", event)
    assert all("temporary-fixture" not in value for value in result.values())
    assert result["path"] == f"/api/v1/{prefix}/[redacted]/"
