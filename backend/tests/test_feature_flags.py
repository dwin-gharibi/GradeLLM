from __future__ import annotations

import uuid

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import include, path
from rest_framework.test import APIClient

from gradellm.configuration import flags, services
from gradellm.configuration.models import FeatureFlag
from gradellm.configuration.resolution import resolve_config
from gradellm.configuration.standalone import ensure_schema
from gradellm.core.registry import RegistryError
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db

urlpatterns = [path("governance/", include("gradellm.configuration.urls"))]

API = "/governance"

PROBE = "governance.assignment-overrides"


@pytest.fixture(scope="session", autouse=True)
def configuration_schema(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        ensure_schema()


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def test_the_same_tenant_always_gets_the_same_answer():
    subject = "6f1c9a2e-0000-4000-8000-000000000001"
    first = flags.bucket_for(PROBE, subject)
    assert all(flags.bucket_for(PROBE, subject) == first for _ in range(100))
    assert 0 <= first < 100


def test_two_flags_do_not_select_the_same_tenants():
    subjects = [str(uuid.uuid4()) for _ in range(400)]
    left = {s for s in subjects if flags.bucket_for("governance.auto-release", s) < 25}
    right = {s for s in subjects if flags.bucket_for("governance.retention-purge", s) < 25}

    overlap = len(left & right) / max(len(left), 1)
    assert 0.05 < overlap < 0.55


def test_a_percentage_rollout_lands_near_its_percentage():
    subjects = [str(uuid.uuid4()) for _ in range(1000)]
    included = sum(1 for s in subjects if flags.bucket_for(PROBE, s) < 30)
    assert 240 < included < 360


def test_raising_a_rollout_only_adds_tenants(tenant):
    tenants = [
        Tenant.objects.create(slug=f"t{index}", name=f"Tenant {index}") for index in range(40)
    ]
    flags.set_rollout(PROBE, 20)
    inside = {t.slug for t in tenants if flags.is_enabled(PROBE, t)}

    flags.set_rollout(PROBE, 60)
    cache.clear()
    wider = {t.slug for t in tenants if flags.is_enabled(PROBE, t)}

    assert inside <= wider, "a tenant already in the rollout must not fall out of it"


def test_an_undeclared_flag_raises_rather_than_answering_false(tenant):
    with pytest.raises(RegistryError, match="unknown feature flag"):
        flags.is_enabled("governance.not-a-flag", tenant)


def test_the_declared_default_applies_with_no_row(tenant):
    assert not FeatureFlag.objects.filter(key=PROBE).exists()
    assert flags.is_enabled(PROBE, tenant) is True
    assert flags.is_enabled(flags.STRICT_RUBRIC_VALIDATION.key, tenant) is False


def test_a_tenant_override_beats_the_rollout(tenant):
    flags.set_rollout(flags.STRICT_RUBRIC_VALIDATION.key, 0)
    assert flags.is_enabled(flags.STRICT_RUBRIC_VALIDATION.key, tenant) is False

    flags.set_tenant_override(flags.STRICT_RUBRIC_VALIDATION.key, tenant, enabled=True)
    assert flags.is_enabled(flags.STRICT_RUBRIC_VALIDATION.key, tenant) is True

    flags.clear_tenant_override(flags.STRICT_RUBRIC_VALIDATION.key, tenant)
    assert flags.is_enabled(flags.STRICT_RUBRIC_VALIDATION.key, tenant) is False


def test_the_kill_switch_beats_an_override_and_a_full_rollout(tenant):
    flags.set_rollout(PROBE, 100)
    flags.set_tenant_override(PROBE, tenant, enabled=True)
    assert flags.is_enabled(PROBE, tenant) is True

    flags.kill(PROBE, actor_label="incident-commander")
    assert flags.is_enabled(PROBE, tenant) is False

    flags.kill(PROBE, killed=False)
    assert flags.is_enabled(PROBE, tenant) is True


def test_a_change_takes_effect_immediately(tenant):
    assert flags.is_enabled(PROBE, tenant) is True
    flags.set_tenant_override(PROBE, tenant, enabled=False)
    assert flags.is_enabled(PROBE, tenant) is False, "a cached answer would be a stale one"


def test_the_report_names_rows_nothing_reads(tenant):
    FeatureFlag.objects.create(key="governance.retired-experiment", default_enabled=True)
    report = flags.flag_report()

    assert "governance.retired-experiment" in report["orphaned"]
    assert {entry["key"] for entry in report["flags"]} == set(flags.FLAGS.names())


def test_an_override_is_audited(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="sre", password="x")
    flags.set_tenant_override(PROBE, tenant, enabled=False, reason="bad override", actor=user)

    entry = AuditLog.objects.get(tenant=tenant, action="feature_flag.override")
    assert entry.payload == {"flag": PROBE, "enabled": False, "reason": "bad override"}
    assert entry.actor == user


def test_the_flag_decides_whether_an_assignment_override_applies(tenant, assignment):
    services.save_configuration(tenant, {"policy": {"auto_release": True}}, reason="course")
    services.set_assignment_override(
        assignment, {"policy": {"auto_release": False}}, reason="final exam"
    )
    assert resolve_config(tenant, assignment).policy.auto_release is False

    flags.set_tenant_override(PROBE, tenant, enabled=False, reason="an override went wrong")
    assert (
        resolve_config(tenant, assignment).policy.auto_release is True
    ), "with the flag off the chain collapses to two layers"


def test_the_flag_stops_auto_release_fleet_wide(tenant, submission, rubric):
    from gradellm.configuration import policy
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.scoring.models import Grade

    services.save_configuration(
        tenant, {"policy": {"auto_release": True, "respect_review_flag": False}}, reason="pilot"
    )
    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    Grade.objects.create(
        tenant=tenant, run=run, total_points=80, max_points=100, confidence=0.9
    )

    assert policy.release_decision(run).release is True

    flags.kill(flags.AUTO_RELEASE.key, actor_label="incident-commander")
    decision = policy.release_decision(run)
    assert decision.release is False
    assert any("fleet-wide" in reason for reason in decision.hold_reasons)


def test_the_flag_turns_rubric_warnings_into_refusals(tenant, rubric):
    from gradellm.configuration.authoring import assert_rubric_gradeable
    from gradellm.core.exceptions import ConfigurationError

    criterion = rubric.criteria.get(key="correctness")
    criterion.modality_weights = {"execution": 0.6, "static": 0.4}
    criterion.save(update_fields=["modality_weights"])

    assert_rubric_gradeable(rubric, tenant=tenant)

    flags.set_tenant_override(flags.STRICT_RUBRIC_VALIDATION.key, tenant, enabled=True)
    with pytest.raises(ConfigurationError, match="execution"):
        assert_rubric_gradeable(rubric, tenant=tenant)


def test_the_flag_is_the_second_switch_on_deleting_data(tenant, submission, rubric):
    from datetime import timedelta

    from gradellm.evaluation.models import EvaluationRun

    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    EvaluationRun.objects.filter(id=run.id).update(
        created_at=run.created_at - timedelta(days=400)
    )
    services.save_configuration(
        tenant, {"retention": {"run_days": 365, "purge_enabled": True}}, reason="policy"
    )

    refused = services.purge_expired(tenant, dry_run=False)
    assert refused["purged"] == {}
    assert flags.RETENTION_PURGE.key in refused["refused"]
    assert EvaluationRun.objects.filter(id=run.id).exists()

    flags.set_tenant_override(flags.RETENTION_PURGE.key, tenant, enabled=True)
    assert services.purge_expired(tenant, dry_run=False)["purged"]["runs"] == 1


@override_settings(ROOT_URLCONF=__name__)
def test_the_api_reports_and_pins_flags(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="ops", password="x")
    Membership.objects.create(tenant=tenant, user=user, role=Role.ADMIN)
    client = APIClient()
    client.force_authenticate(user)

    listing = client.get(f"{API}/flags/")
    assert listing.status_code == 200
    assert listing.data["enabled"][PROBE] is True

    pinned = client.post(f"{API}/flags/{PROBE}/", {"enabled": False}, format="json")
    assert pinned.status_code == 200
    assert pinned.data["enabled"] is False
    assert flags.is_enabled(PROBE, tenant) is False

    refused = client.post(f"{API}/flags/{PROBE}/", {"killed": True}, format="json")
    assert refused.status_code == 403

    unknown = client.post(f"{API}/flags/governance.nope/", {"enabled": True}, format="json")
    assert unknown.status_code == 404
