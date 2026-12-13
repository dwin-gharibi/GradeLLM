from __future__ import annotations

import datetime as dt
import uuid
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.spend import aggregates, catalog, enforcement, ledger, services
from gradellm.spend.limits import RateLimiter
from gradellm.spend.models import (
    CallOutcome,
    CounterScope,
    RunAttribution,
    SpendCounter,
    SpendRecord,
    VirtualKey,
)
from gradellm.spend.tasks import reconcile_spend_counters
from gradellm.spend.windows import BudgetWindow, window_start
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key, resolve_api_key

pytestmark = pytest.mark.django_db


def _redis_reachable() -> bool:
    try:
        RateLimiter().client.ping()
    except Exception:
        return False
    return True


requires_redis = pytest.mark.skipif(
    not _redis_reachable(), reason="needs a reachable Redis to enforce a shared window"
)


@pytest.fixture
def key(tenant):
    return services.create_virtual_key(
        tenant=tenant, name="ci-grader", owner="platform@example.edu", team="platform"
    ).virtual_key


@pytest.fixture
def owner(db):
    return get_user_model().objects.create_user(username="owner", password="test-password")


@pytest.fixture
def client(owner, tenant):
    Membership.objects.create(tenant=tenant, user=owner, role=Role.OWNER)
    api = APIClient()
    api.force_authenticate(user=owner)
    return api


@pytest.fixture
def headers(tenant):
    return {"HTTP_X_TENANT": tenant.slug}


def spend(key, *, usd="0.01", tokens=100, judge="claude", at=None):
    return ledger.record_call(
        tenant=key.tenant,
        virtual_key=key,
        judge=judge,
        model_group=catalog.model_group_for(judge),
        model="claude-opus-5",
        prompt_tokens=tokens,
        completion_tokens=0,
        cost_usd=Decimal(usd),
        latency_ms=120,
        at=at,
    )


def test_a_key_with_no_governance_row_is_unaffected(tenant):
    api_key, raw = issue_api_key(tenant=tenant, name="legacy-ci")

    assert not VirtualKey.objects.filter(api_key=api_key).exists()
    assert resolve_api_key(raw) == api_key

    decision = enforcement.check_call(tenant=tenant, virtual_key=None, model_group="anthropic")
    assert decision.allowed
    assert decision.code == ""


def test_expiry_lives_on_the_credential_and_is_not_duplicated(key):
    assert not hasattr(VirtualKey, "expires_at") or isinstance(VirtualKey.expires_at, property)
    when = timezone.now() + dt.timedelta(days=7)
    services.update_virtual_key(key, expires_at=when)
    key.refresh_from_db()
    key.api_key.refresh_from_db()

    assert key.api_key.expires_at == when
    assert key.expires_at == when


def test_a_spent_daily_budget_refuses_and_names_the_budget(key):
    services.update_virtual_key(
        key, max_budget_usd=Decimal("5.00"), budget_window=BudgetWindow.DAY
    )
    key.refresh_from_db()

    spend(key, usd="4.99")
    assert enforcement.check_call(
        tenant=key.tenant, virtual_key=key, model_group="anthropic"
    ).allowed

    spend(key, usd="0.02")
    decision = enforcement.check_call(
        tenant=key.tenant, virtual_key=key, model_group="anthropic"
    )

    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_BUDGET
    assert "daily budget of $5.00 is spent" in decision.reason
    assert "$5.01" in decision.reason
    assert "max_budget_usd" in decision.reason
    assert decision.budget_share > 1.0


def test_a_weekly_budget_is_counted_over_the_week(key):
    services.update_virtual_key(
        key, max_budget_usd=Decimal("1.00"), budget_window=BudgetWindow.WEEK
    )
    key.refresh_from_db()

    inside = window_start(BudgetWindow.WEEK) + dt.timedelta(minutes=5)
    spend(key, usd="1.50", at=inside)

    decision = enforcement.check_call(tenant=key.tenant, virtual_key=key)
    assert not decision.allowed
    assert "weekly budget of $1.00" in decision.reason


def test_a_key_restricted_to_one_model_group_cannot_use_another(key):
    services.update_virtual_key(key, allowed_model_groups=["local"])
    key.refresh_from_db()

    assert enforcement.check_call(
        tenant=key.tenant, virtual_key=key, model_group="local"
    ).allowed

    decision = enforcement.check_call(
        tenant=key.tenant, virtual_key=key, model_group="anthropic"
    )
    assert not decision.allowed
    assert decision.code == enforcement.CODE_MODEL_NOT_ALLOWED
    assert "'anthropic'" in decision.reason
    assert "local" in decision.reason
    assert "claude" in decision.reason


def test_an_expired_key_is_refused_at_call_time_not_only_at_authentication(key):
    key.api_key.expires_at = timezone.now() - dt.timedelta(hours=1)
    key.api_key.save(update_fields=["expires_at"])
    key.refresh_from_db()

    decision = enforcement.check_call(tenant=key.tenant, virtual_key=key)
    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_EXPIRED
    assert "expired on" in decision.reason


def test_a_disabled_key_is_refused_and_says_when_it_was_disabled(key):
    services.update_virtual_key(key, disabled_at=timezone.now())
    key.refresh_from_db()

    decision = enforcement.check_call(tenant=key.tenant, virtual_key=key)
    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_DISABLED
    assert "disabled" in decision.reason


def test_a_tenants_monthly_budget_stops_every_key_it_holds(tenant, key):
    tenant.monthly_cost_budget_usd = Decimal("2.00")
    tenant.save(update_fields=["monthly_cost_budget_usd"])

    spend(key, usd="2.50")
    decision = enforcement.check_call(tenant=tenant, virtual_key=key)

    assert not decision.allowed
    assert decision.code == enforcement.CODE_TENANT_BUDGET
    assert "monthly model budget" in decision.reason
    assert not enforcement.check_call(tenant=tenant, virtual_key=None).allowed


def test_a_refusal_is_written_to_the_ledger_with_its_code(key):
    services.update_virtual_key(key, allowed_model_groups=["local"])
    key.refresh_from_db()

    from gradellm.spend.meter import SpendMeter

    decision = SpendMeter(tenant=key.tenant, virtual_key=key).guard("claude")

    assert not decision.allowed
    refusal = SpendRecord.objects.get(outcome=CallOutcome.REFUSED)
    assert refusal.refusal_code == enforcement.CODE_MODEL_NOT_ALLOWED
    assert refusal.judge == "claude"
    assert refusal.cost_usd == Decimal("0")


@requires_redis
def test_rpm_is_enforced_across_processes(key):
    services.update_virtual_key(key, rpm_limit=2)
    key.refresh_from_db()

    first, second = RateLimiter(), RateLimiter()
    assert first.client is not second.client

    assert enforcement.check_call(
        tenant=key.tenant, virtual_key=key, rate_limiter=first
    ).allowed
    assert enforcement.check_call(
        tenant=key.tenant, virtual_key=key, rate_limiter=second
    ).allowed

    decision = enforcement.check_call(tenant=key.tenant, virtual_key=key, rate_limiter=first)
    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_RPM
    assert "2 model calls/minute" in decision.reason
    assert 0 < decision.retry_after <= 60

    assert not enforcement.check_call(
        tenant=key.tenant, virtual_key=key, rate_limiter=RateLimiter()
    ).allowed


@requires_redis
def test_tpm_is_enforced_on_tokens_not_on_calls(key):
    services.update_virtual_key(key, tpm_limit=1000, rpm_limit=None)
    key.refresh_from_db()
    rates = RateLimiter()

    assert enforcement.check_call(
        tenant=key.tenant, virtual_key=key, rate_limiter=rates
    ).allowed

    enforcement.record_tokens(
        tenant=key.tenant, virtual_key=key, model_group="anthropic", tokens=1500, rates=rates
    )

    decision = enforcement.check_call(
        tenant=key.tenant, virtual_key=key, rate_limiter=RateLimiter()
    )
    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_TPM
    assert "1,000 tokens/minute" in decision.reason
    assert "1,500" in decision.reason


@requires_redis
def test_a_reservation_is_handed_back_when_a_later_limit_refuses(tenant, key):
    services.update_virtual_key(key, rpm_limit=5)
    key.refresh_from_db()
    tenant.settings = {"model_limits": {"rpm": 1}}
    tenant.save(update_fields=["settings"])

    rates = RateLimiter()
    assert enforcement.check_call(tenant=tenant, virtual_key=key, rate_limiter=rates).allowed

    refused = enforcement.check_call(tenant=tenant, virtual_key=key, rate_limiter=rates)
    assert not refused.allowed
    assert refused.code == enforcement.CODE_TENANT_RPM

    used = rates.peek_all(enforcement.request_key(CounterScope.KEY, key.id))
    assert used == 1


def test_rate_limits_fail_open_when_redis_is_unreachable(key):
    services.update_virtual_key(key, rpm_limit=1, tpm_limit=1)
    key.refresh_from_db()
    dead = RateLimiter(url="redis://127.0.0.1:1/0")

    for _ in range(3):
        decision = enforcement.check_call(tenant=key.tenant, virtual_key=key, rate_limiter=dead)
        assert decision.allowed
        assert decision.degraded


def test_budgets_do_not_depend_on_redis_at_all(key):
    services.update_virtual_key(key, max_budget_usd=Decimal("0.01"), rpm_limit=1)
    key.refresh_from_db()
    spend(key, usd="0.02")

    decision = enforcement.check_call(
        tenant=key.tenant,
        virtual_key=key,
        rate_limiter=RateLimiter(url="redis://127.0.0.1:1/0"),
    )
    assert not decision.allowed
    assert decision.code == enforcement.CODE_KEY_BUDGET


def test_the_ledger_records_a_real_judge_call_end_to_end(submission, rubric, tenant):
    api_key, _ = issue_api_key(tenant=tenant, name="pipeline")
    virtual_key = services.create_virtual_key(tenant=tenant, name="pipeline-key").virtual_key

    run = create_run(submission=submission, rubric=rubric)
    services.attribute_run(run, virtual_key.api_key)
    run_evaluation(run)

    rows = list(SpendRecord.objects.filter(run=run))
    assert rows, "the judge panel should have written to the ledger"
    assert {row.judge for row in rows} == {"heuristic"}
    assert {row.model_group for row in rows} == {"local"}
    assert all(row.outcome == CallOutcome.OK for row in rows)
    assert all(row.virtual_key_id == virtual_key.id for row in rows)
    assert all(row.tenant_id == tenant.id for row in rows)
    assert len(rows) == rubric.criteria.count()
    assert all(row.cost_usd == Decimal("0") for row in rows)
    assert not VirtualKey.objects.filter(api_key=api_key).exists()


def test_a_judge_is_actually_refused_when_the_key_is_out_of_budget(submission, rubric, tenant):
    virtual_key = services.create_virtual_key(
        tenant=tenant, name="broke", max_budget_usd=Decimal("0.01")
    ).virtual_key
    spend(virtual_key, usd="0.05")

    run = create_run(submission=submission, rubric=rubric)
    services.attribute_run(run, virtual_key.api_key)
    run_evaluation(run)

    refusals = SpendRecord.objects.filter(run=run, outcome=CallOutcome.REFUSED)
    assert refusals.count() == rubric.criteria.count()
    assert set(refusals.values_list("refusal_code", flat=True)) == {enforcement.CODE_KEY_BUDGET}
    assert not SpendRecord.objects.filter(run=run, outcome=CallOutcome.OK).exists()

    note = Evidence.objects.filter(run=run, key="judge.refused").first()
    assert note is not None
    assert "daily budget of $0.01 is spent" in note.summary


def test_counters_track_the_ledger_on_the_ordinary_path(key):
    for _ in range(3):
        spend(key, usd="0.25", tokens=40)

    totals = aggregates.key_spend(key)
    assert totals.cost_usd == Decimal("0.75")
    assert totals.calls == 3
    assert totals.prompt_tokens == 120

    tenant_totals = aggregates.tenant_spend(key.tenant)
    assert tenant_totals.cost_usd == Decimal("0.75")

    group = aggregates.rolling(
        tenant=key.tenant,
        scope=CounterScope.MODEL_GROUP,
        subject="anthropic",
        window=BudgetWindow.DAY,
    )
    assert group.cost_usd == Decimal("0.75")


def test_reconciliation_corrects_drift_in_both_directions(key):
    spend(key, usd="1.00")
    assert aggregates.key_spend(key).cost_usd == Decimal("1.00")

    SpendRecord.objects.create(
        tenant=key.tenant,
        virtual_key=key,
        judge="claude",
        model_group="anthropic",
        model="claude-opus-5",
        prompt_tokens=10,
        completion_tokens=5,
        cost_usd=Decimal("0.400000"),
    )
    assert aggregates.key_spend(key).cost_usd == Decimal("1.00")

    report = reconcile_spend_counters()
    assert report["corrected"] >= 1
    assert Decimal(report["drift_usd"]) >= Decimal("0.40")
    assert aggregates.key_spend(key).cost_usd == Decimal("1.40")
    assert aggregates.key_spend(key).calls == 2

    SpendCounter.objects.filter(scope=CounterScope.KEY, subject=str(key.id)).update(
        cost_usd=Decimal("9.99")
    )
    reconcile_spend_counters()
    assert aggregates.key_spend(key).cost_usd == Decimal("1.40")

    counter = SpendCounter.objects.get(scope=CounterScope.KEY, subject=str(key.id))
    assert counter.reconciled_at is not None
    assert counter.last_drift_usd != Decimal("0")


def test_reconciliation_rebuilds_a_counter_that_is_missing_entirely(key):
    spend(key, usd="2.00")
    SpendCounter.objects.all().delete()
    assert aggregates.key_spend(key).cost_usd == Decimal("0")

    reconcile_spend_counters()
    assert aggregates.key_spend(key).cost_usd == Decimal("2.00")
    assert aggregates.tenant_spend(key.tenant).cost_usd == Decimal("2.00")


def test_changing_the_budget_window_does_not_hand_out_a_fresh_budget(key):
    services.update_virtual_key(
        key, max_budget_usd=Decimal("10.00"), budget_window=BudgetWindow.DAY
    )
    key.refresh_from_db()
    spend(key, usd="6.00")

    services.update_virtual_key(key, budget_window=BudgetWindow.MONTH)
    key.refresh_from_db()

    assert aggregates.key_spend(key).cost_usd == Decimal("6.00")


def test_summary_breaks_spend_down_by_key_model_group_and_judge(client, headers, tenant, key):
    other = services.create_virtual_key(tenant=tenant, name="other-key").virtual_key
    spend(key, usd="1.00", judge="claude")
    spend(other, usd="0.25", judge="or-qwen")

    payload = client.get("/api/v1/spend/summary/?window=day", **headers).json()

    assert payload["total_usd"] == "1.250000"
    assert {row["key_name"] for row in payload["by_key"]} == {"ci-grader", "other-key"}
    assert {row["model_group"] for row in payload["by_model_group"]} == {
        "anthropic",
        "openrouter",
    }
    assert {row["judge"] for row in payload["by_judge"]} == {"claude", "or-qwen"}
    top = payload["by_key"][0]
    assert top["key_name"] == "ci-grader" and top["cost_usd"] == "1.000000"


def test_summary_counts_refusals_separately_from_spend(client, headers, key):
    from gradellm.spend.meter import SpendMeter

    services.update_virtual_key(key, allowed_model_groups=["local"])
    key.refresh_from_db()
    spend(key, usd="0.50")
    SpendMeter(tenant=key.tenant, virtual_key=key).guard("claude")

    payload = client.get("/api/v1/spend/summary/", **headers).json()

    assert payload["total_usd"] == "0.500000"
    assert payload["total_calls"] == 1
    assert payload["refusals"] == [{"reason": enforcement.CODE_MODEL_NOT_ALLOWED, "calls": 1}]


def test_the_ledger_endpoint_pages_and_filters(client, headers, tenant, key):
    other = services.create_virtual_key(tenant=tenant, name="second").virtual_key
    for _ in range(3):
        spend(key, usd="0.10", judge="claude")
    spend(other, usd="0.90", judge="or-qwen")

    everything = client.get("/api/v1/spend/ledger/", **headers).json()
    assert everything["count"] == 4
    assert everything["results"][0]["key_name"] in {"ci-grader", "second"}

    by_key = client.get(f"/api/v1/spend/ledger/?key={key.id}", **headers).json()
    assert by_key["count"] == 3
    assert {row["model_group"] for row in by_key["results"]} == {"anthropic"}

    by_model = client.get("/api/v1/spend/ledger/?model_group=openrouter", **headers).json()
    assert by_model["count"] == 1
    assert by_model["results"][0]["key_name"] == "second"

    future = (timezone.now() + dt.timedelta(hours=1)).isoformat()
    assert client.get(f"/api/v1/spend/ledger/?since={future}", **headers).json()["count"] == 0


def test_the_ledger_endpoint_filters_by_run(client, headers, submission, rubric, tenant):
    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    spend(services.create_virtual_key(tenant=tenant, name="unrelated").virtual_key)

    payload = client.get(f"/api/v1/spend/ledger/?run={run.id}", **headers).json()
    assert payload["count"] == rubric.criteria.count()
    assert {row["run_id"] for row in payload["results"]} == {str(run.id)}


def test_forecast_says_too_early_to_say_on_a_young_window(tenant, key):
    start = window_start(BudgetWindow.DAY)
    at = start + dt.timedelta(minutes=20)
    for _ in range(30):
        spend(key, usd="0.10", at=start + dt.timedelta(minutes=1))

    report = services.forecast(tenant, window=BudgetWindow.DAY, at=at)

    assert report["reliable"] is False
    assert report["basis"].startswith("too early to say")
    assert "72" in report["basis"]
    assert Decimal(report["projected_usd"]) > Decimal(report["spent_usd"])


def test_forecast_is_reliable_once_the_window_and_the_sample_are_large_enough(tenant, key):
    start = window_start(BudgetWindow.DAY)
    for _ in range(25):
        spend(key, usd="0.20", at=start + dt.timedelta(minutes=30))

    report = services.forecast(
        tenant, window=BudgetWindow.DAY, at=start + dt.timedelta(hours=12)
    )

    assert report["reliable"] is True
    assert "too early to say" not in report["basis"]
    assert Decimal(report["projected_usd"]) == pytest.approx(Decimal("10.00"), rel=0.01)


def test_a_lifetime_window_is_not_forecast_at_all(tenant, key):
    spend(key, usd="3.00")
    report = services.forecast(tenant, window=BudgetWindow.TOTAL)

    assert report["reliable"] is False
    assert report["projected_usd"] == report["spent_usd"] == "3.000000"
    assert "no window to extrapolate over" in report["basis"]


def test_forecast_over_the_api_labels_a_thin_sample(client, headers, key):
    spend(key, usd="0.10")
    payload = client.get("/api/v1/spend/forecast/?window=month", **headers).json()

    assert payload["reliable"] is False
    assert "too early to say" in payload["basis"]
    assert "too small a sample" in payload["basis"]


def test_an_unknown_window_is_refused_rather_than_silently_defaulted(client, headers):
    response = client.get("/api/v1/spend/summary/?window=fortnight", **headers)
    assert response.status_code == 400
    assert "fortnight" in str(response.json())


def test_creating_a_key_returns_the_secret_exactly_once(client, headers, tenant):
    response = client.post(
        "/api/v1/spend/keys/",
        {
            "name": "grading-bot",
            "max_budget_usd": "25.00",
            "budget_window": "month",
            "allowed_model_groups": ["anthropic", "local"],
            "rpm_limit": 60,
            "tpm_limit": 90000,
            "owner": "ops@example.edu",
            "team": "ops",
            "purpose": "overnight cohort grading",
        },
        format="json",
        **headers,
    )
    assert response.status_code == 201, response.content

    body = response.json()
    secret = body["secret"]
    assert secret.startswith("glm_")
    assert resolve_api_key(secret) is not None

    key_id = body["key"]["id"]
    detail = client.get(f"/api/v1/spend/keys/{key_id}/", **headers).json()
    assert "secret" not in detail
    assert secret not in str(detail)
    assert detail["max_budget_usd"] == "25.0000"
    assert detail["allowed_model_groups"] == ["anthropic", "local"]
    assert detail["spend"] == {
        "window": "month",
        "cost_usd": "0.000000",
        "calls": 0,
        "tokens": 0,
        "budget_usd": "25.000000",
    }


def test_rotating_a_key_replaces_the_secret_and_keeps_the_history(client, headers, key):
    original = key.api_key.hashed_key
    spend(key, usd="0.75")

    response = client.post(f"/api/v1/spend/keys/{key.id}/rotate/", **headers)
    assert response.status_code == 200, response.content

    secret = response.json()["secret"]
    key.api_key.refresh_from_db()
    assert key.api_key.hashed_key != original
    assert resolve_api_key(secret) == key.api_key
    assert aggregates.key_spend(key).cost_usd == Decimal("0.75")
    assert SpendRecord.objects.filter(virtual_key=key).count() == 1


def test_a_typo_in_an_allow_list_is_refused_at_creation(client, headers):
    response = client.post(
        "/api/v1/spend/keys/",
        {"name": "typo", "allowed_model_groups": ["anthropik"]},
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert "anthropik" in str(response.json())


def test_deleting_a_key_revokes_it_and_keeps_its_ledger(client, headers, key):
    spend(key, usd="0.33")

    assert client.delete(f"/api/v1/spend/keys/{key.id}/", **headers).status_code == 204

    key.refresh_from_db()
    key.api_key.refresh_from_db()
    assert key.api_key.revoked_at is not None
    assert key.disabled_at is not None
    assert SpendRecord.objects.filter(virtual_key=key).count() == 1

    decision = enforcement.check_call(tenant=key.tenant, virtual_key=key)
    assert not decision.allowed


def test_updating_a_key_changes_policy_without_touching_the_credential(client, headers, key):
    before = key.api_key.hashed_key

    response = client.patch(
        f"/api/v1/spend/keys/{key.id}/",
        {"rpm_limit": 30, "team": "research"},
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content

    key.refresh_from_db()
    key.api_key.refresh_from_db()
    assert key.rpm_limit == 30
    assert key.team == "research"
    assert key.api_key.hashed_key == before


def test_cross_tenant_reads_are_404(client, headers, owner):
    stranger = Tenant.objects.create(slug="stranger-uni", name="Stranger University")
    theirs = services.create_virtual_key(tenant=stranger, name="theirs").virtual_key
    spend(theirs, usd="7.00")

    assert client.get(f"/api/v1/spend/keys/{theirs.id}/", **headers).status_code == 404
    assert client.post(f"/api/v1/spend/keys/{theirs.id}/rotate/", **headers).status_code == 404
    assert client.delete(f"/api/v1/spend/keys/{theirs.id}/", **headers).status_code == 404

    assert client.get("/api/v1/spend/keys/", **headers).json()["count"] == 0
    assert client.get("/api/v1/spend/ledger/", **headers).json()["count"] == 0
    assert client.get("/api/v1/spend/summary/", **headers).json()["total_usd"] == "0.000000"

    ledger_rows = client.get(f"/api/v1/spend/ledger/?key={theirs.id}", **headers).json()
    assert ledger_rows["count"] == 0


def test_reading_spend_needs_only_analytics_access_but_keys_need_tenant_manage(tenant, headers):
    marker = get_user_model().objects.create_user(username="marker", password="x")
    Membership.objects.create(tenant=tenant, user=marker, role=Role.INSTRUCTOR)
    api = APIClient()
    api.force_authenticate(user=marker)

    assert api.get("/api/v1/spend/summary/", **headers).status_code == 200
    assert api.get("/api/v1/spend/ledger/", **headers).status_code == 200
    assert api.get("/api/v1/spend/keys/", **headers).status_code == 403


def test_attribution_is_taken_from_the_authenticated_key_not_the_request_body(
    tenant, assignment
):
    victim = services.create_virtual_key(tenant=tenant, name="expensive-team").virtual_key
    issued = services.create_virtual_key(
        tenant=tenant, name="caller", scopes=["submission.write", "run.execute"]
    )
    _, raw = issued.virtual_key, issued.secret

    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    response = api.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "learner_name": "Grace Hopper",
            "files": [{"path": "main.py", "content": "def add(a, b):\n    return a + b\n"}],
            "auto_evaluate": True,
            "options": {"virtual_key": str(victim.id)},
        },
        format="json",
    )
    assert response.status_code == 201, response.content

    run_id = response.json()["evaluation"]["run_id"]
    attribution = RunAttribution.objects.get(run_id=run_id)
    assert attribution.virtual_key_id == issued.virtual_key.id


def test_model_groups_are_bounded_and_cover_every_registered_judge():
    from gradellm.judges.base import judge_registry

    groups = catalog.known_groups()
    assert "anthropic" in groups and "local" in groups
    assert len(groups) < 20

    for name in judge_registry.names():
        assert catalog.model_group_for(name) in groups

    unknown = f"plugin-{uuid.uuid4().hex[:8]}"
    assert catalog.model_group_for(unknown) == unknown


class TestModelGroupCatalogue:
    def test_every_group_name_is_a_name(self, settings):
        from gradellm.spend import catalog

        for group in catalog.known_groups():
            assert isinstance(group, str)
            assert group.strip() == group
            assert not group.startswith("{"), f"{group!r} is a serialised object, not a name"
            assert "\n" not in group and len(group) < 64

    def test_the_gateway_groups_do_not_leak_into_it(self, settings):
        from gradellm.spend import catalog

        settings.GRADELLM = {
            **settings.GRADELLM,
            "MODEL_GROUPS": {
                "panel-careful": {
                    "strategy": "first-available",
                    "deployments": [{"name": "opus", "provider": "anthropic"}],
                }
            },
            "JUDGE_MODEL_GROUPS": {},
        }
        groups = catalog.known_groups()
        assert not any(g.startswith("{") for g in groups)
        assert (
            "panel-careful" not in groups
        ), "a gateway group is not something a key's allow-list can name"

    def test_a_judge_override_still_works(self, settings):
        from gradellm.spend import catalog

        settings.GRADELLM = {
            **settings.GRADELLM,
            "JUDGE_MODEL_GROUPS": {"heuristic": "in-house"},
        }
        assert catalog.model_group_for("heuristic") == "in-house"
        assert "in-house" in catalog.known_groups()

    def test_a_malformed_override_degrades_to_the_built_ins(self, settings):
        from gradellm.spend import catalog

        settings.GRADELLM = {
            **settings.GRADELLM,
            "JUDGE_MODEL_GROUPS": {"heuristic": {"deployments": []}},
        }
        assert catalog.model_group_for("heuristic") == "local"

    def test_every_group_lists_the_judges_that_bill_to_it(self):
        from gradellm.spend import catalog

        for group in catalog.known_groups():
            judges = catalog.judges_in(group)
            assert judges, f"{group} has no judge billing to it, so no key needs to name it"
            for judge in judges:
                assert catalog.model_group_for(judge) == group


def test_team_spend_for_identically_named_teams_stays_with_the_organisation(
    client, headers, tenant, key
):
    other = Tenant.objects.create(name="Elsewhere", slug="elsewhere")
    theirs = services.create_virtual_key(
        tenant=other, name="ci-grader", team="platform"
    ).virtual_key
    another = services.create_virtual_key(
        tenant=tenant, name="teaching-key", team="teaching"
    ).virtual_key
    spend(key, usd="0.50", tokens=30)
    spend(another, usd="0.25", tokens=10)
    spend(theirs, usd="9.00", tokens=900)
    result = client.get("/api/v1/spend/summary/", **headers).json()
    assert {(row["team"], row["tokens"], row["cost_usd"]) for row in result["by_key"]} == {
        ("platform", 30, "0.500000"),
        ("teaching", 10, "0.250000"),
    }
    matching = client.get("/api/v1/spend/keys/?team=platform", **headers).json()
    assert [row["id"] for row in matching["results"]] == [str(key.id)]
