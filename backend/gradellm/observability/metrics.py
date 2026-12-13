from __future__ import annotations

import os

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    multiprocess,
)

STEP_BUCKETS = (0.05, 0.25, 1, 2.5, 5, 10, 30, 60, 120, 300, 600)
RUN_BUCKETS = (1, 5, 15, 30, 60, 120, 300, 600, 1800)
JUDGE_BUCKETS = (0.5, 1, 2, 5, 10, 20, 40, 80, 160)
HTTP_BUCKETS = (0.005, 0.025, 0.1, 0.25, 0.5, 1, 2.5, 5, 10)


runs_total = Counter(
    "gradellm_runs_total",
    "Evaluation runs that reached a terminal state.",
    ["status"],
)
run_duration = Histogram(
    "gradellm_run_duration_seconds",
    "Wall-clock time from run start to grade.",
    buckets=RUN_BUCKETS,
)
run_confidence = Histogram(
    "gradellm_run_confidence",
    "Confidence attached to released grades.",
    buckets=(0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0),
)
escalations_total = Counter(
    "gradellm_escalations_total",
    "Grades held for a human, by the reason that held them.",
    ["reason"],
)

step_duration = Histogram(
    "gradellm_step_duration_seconds",
    "Worker execution time.",
    ["worker"],
    buckets=STEP_BUCKETS,
)
step_outcomes = Counter(
    "gradellm_step_outcomes_total",
    "Worker executions by outcome.",
    ["worker", "outcome"],
)
cache_lookups = Counter(
    "gradellm_step_cache_lookups_total",
    "Step cache lookups. The hit ratio is the main cost lever in the system.",
    ["worker", "result"],
)

evidence_written = Counter(
    "gradellm_evidence_written_total",
    "Evidence rows persisted, by modality.",
    ["modality"],
)


judge_requests = Counter(
    "gradellm_judge_requests_total",
    "Judge invocations by outcome.",
    ["judge", "outcome"],
)
judge_latency = Histogram(
    "gradellm_judge_latency_seconds",
    "Time for one judge to return a verdict.",
    ["judge"],
    buckets=JUDGE_BUCKETS,
)
judge_cost = Counter(
    "gradellm_judge_cost_usd_total",
    "Model spend, in USD.",
    ["judge"],
)
judge_tokens = Counter(
    "gradellm_judge_tokens_total",
    "Tokens consumed by judges.",
    ["judge"],
)
judge_disagreement = Histogram(
    "gradellm_judge_disagreement",
    "Spread across a panel on one criterion.",
    buckets=(0.0, 0.02, 0.05, 0.1, 0.15, 0.2, 0.3, 0.5),
)


model_calls = Counter(
    "gradellm_model_calls_total",
    "Model completions attempted, by how they ended.",
    ["judge", "outcome"],
)
model_call_latency = Histogram(
    "gradellm_model_call_latency_seconds",
    "Time for one model completion, measured around the provider.",
    ["judge"],
    buckets=JUDGE_BUCKETS,
)
model_call_cost = Counter(
    "gradellm_model_call_cost_usd_total",
    "Money spent on model completions, in USD.",
    ["judge"],
)
model_call_tokens = Counter(
    "gradellm_model_call_tokens_total",
    "Tokens bought by model completions. A replay buys none.",
    ["judge"],
)
model_cache_lookups = Counter(
    "gradellm_model_cache_lookups_total",
    "Model response cache lookups. `result` is hit | miss | disabled | "
    "unkeyable | error; an error means Redis was unreachable and the call was "
    "made anyway.",
    ["result"],
)
model_cache_cost_saved = Counter(
    "gradellm_model_cache_cost_saved_usd_total",
    "What the completions served from cache originally cost, in USD.",
    ["judge"],
)
guardrail_findings = Counter(
    "gradellm_guardrail_findings_total",
    "Guardrail detections, by the guardrail and what it did about them.",
    ["guardrail", "action"],
)


spend_usd = Counter(
    "gradellm_spend_usd_total",
    "Model spend recorded in the ledger, in USD.",
    ["model_group"],
)
spend_tokens = Counter(
    "gradellm_spend_tokens_total",
    "Tokens billed to a model group.",
    ["model_group", "direction"],
)
spend_calls = Counter(
    "gradellm_spend_calls_total",
    "Model calls recorded in the ledger, by how they ended.",
    ["model_group", "outcome"],
)
limit_rejections = Counter(
    "gradellm_spend_limit_rejections_total",
    "Model calls refused before they were made, by the limit that fired.",
    ["reason"],
)
budget_utilisation = Histogram(
    "gradellm_budget_utilisation",
    "Share of a budget window consumed, sampled at each admission check.",
    ["scope"],
    buckets=(0.25, 0.5, 0.75, 0.9, 0.95, 1.0, 1.25, 2.0),
)
spend_counter_drift = Counter(
    "gradellm_spend_counter_drift_usd_total",
    "Absolute correction reconciliation applied to spend counters, in USD.",
)


gateway_attempts = Counter(
    "gradellm_gateway_attempts_total",
    "Calls to one deployment, by how they ended.",
    ["group", "deployment", "outcome"],
)
gateway_fallbacks = Counter(
    "gradellm_gateway_fallbacks_total",
    "Times the router moved on to the next deployment in a group.",
    ["group"],
)
gateway_cooldowns = Counter(
    "gradellm_gateway_cooldowns_total",
    "Deployments taken out of rotation, by cooldown or quarantine.",
    ["deployment"],
)
gateway_retries = Counter(
    "gradellm_gateway_retries_total",
    "Retries against the same deployment, by what provoked them.",
    ["deployment", "reason"],
)
gateway_latency = Histogram(
    "gradellm_gateway_latency_seconds",
    "Time for one deployment to return a completion.",
    ["deployment"],
    buckets=JUDGE_BUCKETS,
)


sandbox_sessions = Counter(
    "gradellm_sandbox_sessions_total",
    "Sandbox sessions by outcome.",
    ["provider", "outcome"],
)
sandbox_duration = Histogram(
    "gradellm_sandbox_duration_seconds",
    "Time spent inside a sandbox session.",
    ["provider"],
    buckets=STEP_BUCKETS,
)


queue_depth = Gauge(
    "gradellm_queue_depth",
    "Tasks waiting on a Celery queue.",
    ["queue"],
    multiprocess_mode="max",
)
submissions_ingested = Counter(
    "gradellm_submissions_ingested_total",
    "Submissions accepted, by the source they arrived from.",
    ["source"],
)
connector_syncs = Counter(
    "gradellm_connector_syncs_total",
    "Integration syncs by connector and outcome.",
    ["connector", "outcome"],
)
connector_sync_latency = Histogram(
    "gradellm_integration_sync_duration_seconds",
    "Duration of inbound connector syncs.",
    ["connector"],
    buckets=HTTP_BUCKETS,
)
connector_deliveries = Counter(
    "gradellm_integration_deliver_total",
    "Outbound integration deliveries by connector and outcome.",
    ["connector", "outcome"],
)
connector_delivery_latency = Histogram(
    "gradellm_integration_deliver_duration_seconds",
    "Duration of outbound integration deliveries.",
    ["connector"],
    buckets=HTTP_BUCKETS,
)
egress_denied = Counter(
    "gradellm_integration_egress_denied_total",
    "Outbound integration requests blocked by egress SSRF policy.",
    ["purpose"],
)
integration_circuit_open = Gauge(
    "gradellm_integration_circuit_open",
    "Whether an integration circuit breaker is currently open (1) or closed (0).",
    ["connector"],
    multiprocess_mode="max",
)


http_requests = Counter(
    "gradellm_http_requests_total",
    "API requests.",
    ["method", "route", "status"],
)
http_duration = Histogram(
    "gradellm_http_request_duration_seconds",
    "API request latency.",
    ["method", "route"],
    buckets=HTTP_BUCKETS,
)
http_in_flight = Gauge(
    "gradellm_http_requests_in_flight",
    "Requests currently being served.",
    multiprocess_mode="livesum",
)


def build_registry() -> CollectorRegistry:
    if not os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        from prometheus_client import REGISTRY

        return REGISTRY

    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)
    return registry


def observe_queue_depths() -> dict[str, int]:
    from django.conf import settings

    depths: dict[str, int] = {}
    try:
        import redis

        client = redis.Redis.from_url(settings.CELERY_BROKER_URL)
        for queue in settings.CELERY_QUEUES_IN_USE:
            depth = int(client.llen(queue) or 0)
            queue_depth.labels(queue=queue).set(depth)
            depths[queue] = depth
    except Exception:
        return depths
    return depths
