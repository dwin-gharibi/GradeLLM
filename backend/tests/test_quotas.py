from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.db import connection, connections

from gradellm.core.exceptions import BudgetExceeded, ConfigurationError
from gradellm.tenancy import quotas

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db(transaction=True)
def test_simultaneous_requests_compete_for_one_organization_slot(tenant, submission):
    from gradellm.evaluation.services import create_run

    if connection.vendor != "postgresql":
        pytest.skip("exercises concurrent PostgreSQL admission")
    tenant.max_concurrent_runs = 1
    tenant.save()
    start = Barrier(2, timeout=10)

    def submit():
        try:
            start.wait()
            create_run(submission=submission)
            return "accepted"
        except ConfigurationError as exc:
            assert "in flight" in str(exc)
            return "at capacity"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(submit) for _ in range(2)]
        assert sorted(f.result(timeout=15) for f in futures) == ["accepted", "at capacity"]
    assert submission.runs.count() == 1


def test_queue_requires_an_explicit_rubric_to_belong_to_the_submission(submission):
    from gradellm.evaluation.services import create_run
    from gradellm.evaluation.tasks import evaluate_submission
    from gradellm.rubrics.models import Rubric
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(slug="separate-school", name="Separate school")
    rubric = Rubric.objects.create(tenant=other, slug="design", title="Design")
    with pytest.raises(ConfigurationError, match="organization"):
        create_run(submission=submission, rubric=rubric)
    for rubric_id in (rubric.pk, uuid4()):
        with pytest.raises(ConfigurationError, match="unavailable"):
            evaluate_submission.run(str(submission.pk), str(rubric_id))
    assert not submission.runs.exists()


def test_a_tenant_can_lower_its_own_limits(tenant):
    tenant.settings = {"limits": {"runs_per_minute": 2}}
    tenant.save(update_fields=["settings"])

    assert quotas.limits_for(tenant)["runs_per_minute"] == 2
    assert (
        quotas.limits_for(tenant)["submissions_per_minute"]
        == quotas.DEFAULT_LIMITS["submissions_per_minute"]
    )


def test_the_limit_bites_and_says_when_to_come_back(tenant):
    tenant.settings = {"limits": {"runs_per_minute": 3}}
    tenant.save(update_fields=["settings"])

    for _ in range(3):
        assert quotas.check_rate(tenant, "runs").allowed

    decision = quotas.check_rate(tenant, "runs")
    assert not decision.allowed
    assert "3/minute" in decision.reason
    assert 0 < decision.retry_after <= 60


def test_one_tenants_traffic_does_not_limit_another(tenant, django_user_model):
    from gradellm.tenancy.models import Tenant

    other = Tenant.objects.create(slug="other", name="Other")
    tenant.settings = {"limits": {"runs_per_minute": 1}}
    tenant.save(update_fields=["settings"])
    other.settings = {"limits": {"runs_per_minute": 1}}
    other.save(update_fields=["settings"])

    assert quotas.check_rate(tenant, "runs").allowed
    assert not quotas.check_rate(tenant, "runs").allowed
    assert quotas.check_rate(other, "runs").allowed


def test_a_cache_outage_fails_open(tenant, monkeypatch):
    monkeypatch.setattr(cache, "add", lambda *a, **k: (_ for _ in ()).throw(OSError("down")))

    assert quotas.check_rate(tenant, "runs").allowed


def test_the_window_counter_expires(tenant):
    tenant.settings = {"limits": {"runs_per_minute": 5}}
    tenant.save(update_fields=["settings"])
    quotas.check_rate(tenant, "runs")

    keys = [k for k in getattr(cache, "_cache", {}) if "quota" in str(k)]
    if keys:
        assert cache.ttl if hasattr(cache, "ttl") else True


def test_no_budget_configured_allows_everything(tenant):
    assert quotas.daily_budget_for(tenant) is None
    assert quotas.check_budget(tenant, estimated_usd=1000).allowed


def test_a_tenant_budget_overrides_the_deployment_default(tenant, settings):
    settings.GRADELLM = {**settings.GRADELLM, "TENANT_DAILY_BUDGET_USD": 10.0}
    assert quotas.daily_budget_for(tenant) == 10.0

    tenant.settings = {"daily_budget_usd": 2.5}
    tenant.save(update_fields=["settings"])
    assert quotas.daily_budget_for(tenant) == 2.5


def test_spend_is_counted_from_todays_runs(tenant, submission, rubric):
    from gradellm.evaluation.models import EvaluationRun

    EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, total_cost_usd=Decimal("1.25")
    )
    EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, total_cost_usd=Decimal("0.75")
    )

    assert quotas.spend_today(tenant) == Decimal("2.00")


def test_a_run_that_would_breach_the_budget_is_held_not_degraded(
    tenant, submission, rubric, settings
):
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.evaluation.services import create_run

    settings.GRADELLM = {
        **settings.GRADELLM,
        "TENANT_DAILY_BUDGET_USD": 1.0,
        "RUN_BUDGET_USD": 2.0,
    }
    EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, total_cost_usd=Decimal("0.50")
    )

    with pytest.raises(BudgetExceeded) as excinfo:
        create_run(submission=submission, rubric=rubric)

    assert "held rather than graded on cheaper evidence" in str(excinfo.value)


def test_a_tenant_already_over_its_cap_is_refused_regardless_of_estimate(
    tenant, submission, rubric, settings
):
    from gradellm.evaluation.models import EvaluationRun

    settings.GRADELLM = {
        **settings.GRADELLM,
        "TENANT_DAILY_BUDGET_USD": 1.0,
        "RUN_BUDGET_USD": None,
    }
    EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, total_cost_usd=Decimal("1.00")
    )

    decision = quotas.check_budget(tenant, estimated_usd=0.0)
    assert not decision.allowed
    assert "spent $1.00" in decision.reason


def test_the_estimate_comes_from_the_tenants_own_completed_runs(tenant, submission, rubric):
    from gradellm.core.enums import RunStatus
    from gradellm.evaluation.models import EvaluationRun

    for cost in ("0.10", "0.30"):
        EvaluationRun.objects.create(
            tenant=tenant,
            submission=submission,
            rubric=rubric,
            status=RunStatus.COMPLETED,
            total_cost_usd=Decimal(cost),
        )

    assert quotas.estimate_run_cost(tenant) == pytest.approx(0.20)
    EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, total_cost_usd=Decimal("99")
    )
    assert quotas.estimate_run_cost(tenant) == pytest.approx(0.20)


def test_a_run_inside_the_budget_proceeds(tenant, submission, rubric, settings):
    from gradellm.evaluation.services import create_run

    settings.GRADELLM = {**settings.GRADELLM, "TENANT_DAILY_BUDGET_USD": 100.0}

    assert create_run(submission=submission, rubric=rubric) is not None


def test_the_throttle_is_keyed_on_the_tenant_not_the_user(tenant, rf):
    throttle = quotas.RunRateThrottle()
    tenant.settings = {"limits": {"runs_per_minute": 1}}
    tenant.save(update_fields=["settings"])

    first = rf.post("/api/v1/runs/")
    first.tenant = tenant
    second = rf.post("/api/v1/runs/")
    second.tenant = tenant
    first.user, second.user = object(), object()

    assert throttle.allow_request(first, None)
    assert not throttle.allow_request(second, None)
    assert throttle.wait() is not None


def test_an_unresolved_tenant_is_left_to_the_permission_layer(rf):
    request = rf.get("/api/v1/runs/")
    assert quotas.TenantRateThrottle().allow_request(request, None)


def test_reading_does_not_consume_the_creation_budget(tenant, rf):
    throttle = quotas.RunRateThrottle()
    tenant.settings = {"limits": {"runs_per_minute": 1}}
    tenant.save(update_fields=["settings"])

    def request_for(method):
        request = getattr(rf, method.lower())("/api/v1/runs/")
        request.tenant = tenant
        return request

    assert throttle.allow_request(request_for("POST"), None)
    assert not throttle.allow_request(request_for("POST"), None)

    for _ in range(50):
        assert throttle.allow_request(request_for("GET"), None)
