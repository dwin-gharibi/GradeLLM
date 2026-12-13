from __future__ import annotations

from datetime import timedelta

import pytest
import yaml
from django.core.cache import cache
from django.test import override_settings
from django.urls import include, path
from rest_framework.test import APIClient

from gradellm.configuration import services
from gradellm.configuration.models import ConfigurationVersion
from gradellm.configuration.resolution import (
    resolve_config,
    run_options_for,
    sandbox_limits_for,
    source_map,
    tenant_payload,
)
from gradellm.configuration.standalone import ensure_schema
from gradellm.tenancy import quotas
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db

urlpatterns = [path("governance/", include("gradellm.configuration.urls"))]

API = "/governance"


@pytest.fixture(scope="session", autouse=True)
def configuration_schema(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        ensure_schema()


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def admin_client(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="ops", password="x")
    Membership.objects.create(tenant=tenant, user=user, role=Role.ADMIN)
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_a_misspelled_setting_is_named_and_corrected(tenant):
    report = services.validate_change(tenant, {"quotas": {"runs_per_min": 5}})

    assert not report.valid
    message = report.errors[0].message
    assert "runs_per_min" in message
    assert "runs_per_minute" in message


def test_a_string_is_not_a_number(tenant):
    report = services.validate_change(tenant, {"quotas": {"runs_per_minute": "5"}})

    assert not report.valid
    assert report.errors[0].path == "quotas.runs_per_minute"
    assert "valid number" in report.errors[0].message or "integer" in report.errors[0].message


def test_an_out_of_range_value_is_refused(tenant):
    report = services.validate_change(tenant, {"policy": {"min_release_confidence": 1.5}})

    assert not report.valid
    assert report.errors[0].path == "policy.min_release_confidence"


def test_a_contradiction_between_sections_is_only_visible_once_merged(tenant):
    report = services.validate_change(
        tenant, {"grading": {"run_budget_usd": 2.0}, "quotas": {"daily_budget_usd": 1.0}}
    )

    assert not report.valid
    assert "every run would be refused" in report.errors[0].message


def test_an_unisolated_sandbox_needs_saying_so_out_loud(tenant):
    refused = services.validate_change(tenant, {"sandbox": {"provider": "local"}})
    assert not refused.valid
    assert "does not isolate untrusted code" in refused.errors[0].message

    accepted = services.validate_change(
        tenant, {"sandbox": {"provider": "local", "allow_unisolated": True}}
    )
    assert accepted.valid


def test_an_unknown_judge_is_rejected_with_the_available_list(tenant):
    report = services.validate_change(tenant, {"judges": {"panel": ["claude-3.7"]}})

    assert not report.valid
    assert "heuristic" in report.errors[0].message


def test_warnings_do_not_block_but_are_recorded(tenant):
    report = services.validate_change(tenant, {"policy": {"auto_release": True}})

    assert report.valid
    assert any("confidence floor" in issue.message for issue in report.warnings)

    version = services.save_configuration(
        tenant, {"policy": {"auto_release": True}}, reason="pilot"
    )
    assert version.notes, "an accepted warning should stay next to the change that accepted it"


def test_the_deployment_layer_comes_from_settings(tenant, settings):
    settings.GRADELLM = {**settings.GRADELLM, "STEP_TIMEOUT_S": 45}
    cache.clear()

    config = resolve_config(tenant)
    assert config.grading.step_timeout_s == 45
    assert config.judges.panel == ["heuristic"]
    assert source_map(tenant)["grading.step_timeout_s"] == "deployment"


def test_a_tenant_layer_stays_sparse_so_it_keeps_inheriting(tenant, settings):
    services.save_configuration(tenant, {"quotas": {"runs_per_minute": 7}}, reason="quiet term")

    version = ConfigurationVersion.objects.get(tenant=tenant, version=1)
    assert version.payload == {"quotas": {"runs_per_minute": 7}}

    settings.GRADELLM = {**settings.GRADELLM, "STEP_TIMEOUT_S": 300}
    cache.clear()
    config = resolve_config(tenant)
    assert config.quotas.runs_per_minute == 7
    assert config.grading.step_timeout_s == 300


def test_an_assignment_narrows_the_tenant_layer(tenant, assignment):
    services.save_configuration(
        tenant,
        {"policy": {"auto_release": True, "min_release_confidence": 0.5}},
        reason="course",
    )
    services.set_assignment_override(
        assignment, {"policy": {"auto_release": False}}, reason="final exam"
    )

    assert resolve_config(tenant).policy.auto_release is True
    scoped = resolve_config(tenant, assignment)
    assert scoped.policy.auto_release is False
    assert scoped.policy.min_release_confidence == 0.5
    assert source_map(tenant, assignment)["policy.auto_release"] == "assignment"


def test_a_quota_saved_here_is_honoured_by_the_quota_reader(tenant):
    services.save_configuration(
        tenant,
        {"quotas": {"runs_per_minute": 3, "daily_budget_usd": 25.0, "max_concurrent_runs": 2}},
        reason="cap the pilot cohort",
    )
    tenant.refresh_from_db()

    assert quotas.limits_for(tenant)["runs_per_minute"] == 3
    assert quotas.daily_budget_for(tenant) == 25.0
    assert (
        quotas.limits_for(tenant)["submissions_per_minute"]
        == quotas.DEFAULT_LIMITS["submissions_per_minute"]
    )

    for _ in range(3):
        assert quotas.check_rate(tenant, "runs").allowed
    decision = quotas.check_rate(tenant, "runs")
    assert not decision.allowed
    assert "3/minute" in decision.reason


def test_max_concurrent_runs_reaches_create_run(tenant, submission, rubric):
    from gradellm.core.exceptions import ConfigurationError
    from gradellm.evaluation.services import create_run

    services.save_configuration(
        tenant, {"quotas": {"max_concurrent_runs": 2}}, reason="protect the workers"
    )
    tenant.refresh_from_db()
    submission.tenant = tenant

    create_run(submission=submission, rubric=rubric)
    create_run(submission=submission, rubric=rubric)
    with pytest.raises(ConfigurationError, match="limit 2"):
        create_run(submission=submission, rubric=rubric)


def test_run_options_change_the_plan_the_orchestrator_builds(tenant, submission, rubric):
    from gradellm.evaluation.orchestrator import Orchestrator
    from gradellm.evaluation.services import create_run

    baseline = create_run(
        submission=submission, rubric=rubric, options=run_options_for(tenant, None)
    )
    assert "integrity.similarity" in {
        s.worker_name for s in Orchestrator(baseline).plan().steps
    }

    services.save_configuration(
        tenant,
        {
            "grading": {
                "excluded_workers": ["integrity.similarity"],
                "step_timeout_s": 42,
                "run_budget_usd": 1.5,
                "enable_step_cache": False,
                "judge_mode": "exam",
                "seed": 7,
            },
            "judges": {
                "panel": ["heuristic"],
                "agentic_panel": ["langgraph-free"],
                "max_panel_size": 1,
            },
        },
        reason="this cohort submits shared starter code",
    )

    options = run_options_for(tenant, None)
    assert options["step_timeout_s"] == 42
    assert options["worker_config"]["judge.panel"]["judges"] == ["heuristic"]
    assert options["worker_config"]["judge.agentic"]["agentic_judges"] == ["langgraph-free"]

    scoped = create_run(submission=submission, rubric=rubric, options=options)
    workers = {step.worker_name for step in Orchestrator(scoped).plan().steps}
    assert "integrity.similarity" not in workers
    assert scoped.options["step_timeout_s"] == 42
    assert scoped.options["budget_usd"] == 1.5
    assert scoped.options["no_cache"] is True
    assert scoped.options["judge_mode"] == "exam"
    assert scoped.options["seed"] == 7


def test_a_judge_panel_is_trimmed_to_the_tenant_ceiling(tenant, assignment):
    services.save_configuration(
        tenant, {"judges": {"panel": ["heuristic"], "max_panel_size": 2}}, reason="cost"
    )
    services.set_assignment_override(
        assignment,
        {"judges": {"panel": ["heuristic", "claude", "claude-fast", "or-qwen"]}},
        reason="the exam wants a panel",
    )

    panel = run_options_for(tenant, assignment)["worker_config"]["judge.panel"]["judges"]
    assert panel == ["heuristic", "claude"]


def test_sandbox_limits_follow_the_configuration(tenant):
    from gradellm.sandbox.base import is_command_allowed

    services.save_configuration(
        tenant,
        {"sandbox": {"provider": "local", "allow_unisolated": True, "timeout_s": 1}},
        reason="CI only",
    )
    limits = sandbox_limits_for(tenant)
    assert limits.timeout_s == 1

    allowed, reason = is_command_allowed("curl https://example.com", limits)
    assert not allowed and "network" in reason.lower()

    services.save_configuration(
        tenant,
        {
            "sandbox": {
                "provider": "local",
                "allow_unisolated": True,
                "timeout_s": 1,
                "network": True,
            }
        },
        reason="this rubric fetches a public dataset",
    )
    allowed, _ = is_command_allowed("curl https://example.com", sandbox_limits_for(tenant))
    assert allowed


def test_the_command_ceiling_stops_a_runaway_session(tenant):
    from gradellm.sandbox.providers import LocalSandbox

    services.save_configuration(
        tenant,
        {
            "sandbox": {
                "provider": "local",
                "allow_unisolated": True,
                "max_commands": 2,
                "memory_mb": 256,
                "cpus": 0.5,
            }
        },
        reason="one criterion needs to run the tests",
    )
    limits = sandbox_limits_for(tenant)
    assert (limits.memory_mb, limits.cpus, limits.max_commands) == (256, 0.5, 2)

    sandbox = LocalSandbox()
    with sandbox.create(files={"noop.txt": b""}, limits=limits) as session:
        assert session.exec("true").ok
        assert session.exec("true").ok
        refused = session.exec("true")
    assert not refused.ok
    assert "2" in refused.stderr


def test_the_sandbox_timeout_is_the_one_the_tenant_set(tenant):
    from gradellm.sandbox.providers import LocalSandbox

    services.save_configuration(
        tenant,
        {"sandbox": {"provider": "local", "allow_unisolated": True, "timeout_s": 1}},
        reason="CI only",
    )
    sandbox = LocalSandbox()
    with sandbox.create(files={"noop.txt": b""}, limits=sandbox_limits_for(tenant)) as session:
        result = session.exec("sleep 5")

    assert result.timed_out
    assert "1s" in result.stderr


def test_the_provider_is_refused_when_it_cannot_isolate(tenant):
    from gradellm.configuration.resolution import sandbox_provider_for

    services.save_configuration(
        tenant,
        {"sandbox": {"provider": "local", "allow_unisolated": True}},
        reason="internal use",
    )
    assert sandbox_provider_for(tenant) == "local"

    ConfigurationVersion.objects.filter(tenant=tenant).update(
        payload={"sandbox": {"provider": "local", "allow_unisolated": False}}
    )
    cache.clear()
    assert sandbox_provider_for(tenant) is None


def test_history_records_who_changed_what_and_why(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="dean", password="x")
    services.save_configuration(
        tenant, {"quotas": {"runs_per_minute": 10}}, actor=user, reason="term starts"
    )
    services.save_configuration(
        tenant, {"quotas": {"runs_per_minute": 40}}, actor=user, reason="exam week"
    )

    history = services.history(tenant)
    assert [entry["version"] for entry in history] == [2, 1]
    assert history[0]["actor"] == str(user)
    assert history[0]["reason"] == "exam week"
    assert "10 -> 40" in history[0]["summary"]


def test_a_diff_is_computed_between_any_two_versions(tenant):
    services.save_configuration(tenant, {"quotas": {"runs_per_minute": 10}}, reason="one")
    services.save_configuration(
        tenant,
        {"quotas": {"runs_per_minute": 10}, "policy": {"auto_release": True}},
        reason="two",
    )

    changes = services.diff_versions(tenant, from_version=1, to_version=2)
    assert [(c.path, c.kind, c.after) for c in changes] == [
        ("policy.auto_release", "added", True)
    ]


def test_a_rollback_restores_the_payload_and_the_projection(tenant):
    services.save_configuration(tenant, {"quotas": {"runs_per_minute": 10}}, reason="term")
    services.save_configuration(tenant, {"quotas": {"runs_per_minute": 5000}}, reason="oops")
    tenant.refresh_from_db()
    assert quotas.limits_for(tenant)["runs_per_minute"] == 5000

    restored = services.rollback(tenant, version=1, reason="that was wrong")
    tenant.refresh_from_db()

    assert restored.version == 3
    assert restored.restored_from == 1
    assert restored.payload == {"quotas": {"runs_per_minute": 10}}
    assert quotas.limits_for(tenant)["runs_per_minute"] == 10
    assert [entry["version"] for entry in services.history(tenant)] == [3, 2, 1]


def test_rolling_back_to_a_version_that_does_not_exist_says_so(tenant):
    from gradellm.core.exceptions import ConfigurationError

    with pytest.raises(ConfigurationError, match="no configuration version 9"):
        services.rollback(tenant, version=9)


def test_every_change_lands_in_the_audit_log_with_a_diff(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="registrar", password="x")
    services.save_configuration(
        tenant, {"quotas": {"runs_per_minute": 10}}, actor=user, reason="term"
    )
    services.rollback(tenant, version=1, actor=user, reason="undo")

    entries = list(AuditLog.objects.filter(tenant=tenant).order_by("created_at"))
    actions = [entry.action for entry in entries]
    assert actions == ["configuration.updated", "configuration.rolled_back"]
    assert entries[0].actor == user
    assert entries[0].payload["diff"][0]["path"] == "quotas.runs_per_minute"
    assert entries[1].payload["restored_from"] == 1


def test_export_is_sparse_and_imports_into_another_tenant(tenant):
    services.save_configuration(
        tenant,
        {"quotas": {"runs_per_minute": 11}, "policy": {"late": {"penalty_per_day": 0.1}}},
        reason="course policy",
    )
    exported = services.export_yaml(tenant)
    assert "runs_per_minute: 11" in exported
    assert "step_timeout_s" not in exported

    other = Tenant.objects.create(slug="second-uni", name="Second University")
    services.import_yaml(other, exported, reason="copied from the pilot")

    assert resolve_config(other).quotas.runs_per_minute == 11
    assert resolve_config(other).policy.late.penalty_per_day == 0.1


def test_importing_rubbish_is_refused(tenant):
    with pytest.raises(services.ConfigurationInvalid):
        services.import_yaml(tenant, "quotas:\n  runs_per_minute: not-a-number\n")


def test_retention_reports_and_then_deletes(tenant, submission, rubric):
    from gradellm.configuration import flags
    from gradellm.evaluation.models import EvaluationRun

    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    EvaluationRun.objects.filter(id=run.id).update(
        created_at=run.created_at - timedelta(days=400)
    )
    services.save_configuration(
        tenant,
        {"retention": {"run_days": 365, "purge_enabled": True}},
        reason="data protection review",
    )
    flags.set_tenant_override(flags.RETENTION_PURGE.key, tenant, enabled=True)

    plan = services.retention_plan(tenant)
    assert plan["targets"]["runs"]["expired"] == 1
    assert plan["targets"]["evidence"] == {"days": None, "expired": 0}
    assert plan["targets"]["audit_logs"] == {"days": None, "expired": 0}
    assert services.purge_expired(tenant, dry_run=True)["purged"] == {}
    assert EvaluationRun.objects.filter(id=run.id).exists()

    result = services.purge_expired(tenant, dry_run=False)
    assert result["purged"]["runs"] >= 1
    assert not EvaluationRun.objects.filter(id=run.id).exists()
    assert AuditLog.objects.filter(tenant=tenant, action="retention.purged").exists()


@override_settings(ROOT_URLCONF=__name__)
def test_the_api_reads_validates_saves_diffs_and_rolls_back(admin_client, tenant):
    read = admin_client.get(f"{API}/config/")
    assert read.status_code == 200
    assert read.data["resolved"]["judges"]["panel"] == ["heuristic"]
    assert read.data["version"] is None

    invalid = admin_client.post(
        f"{API}/config/validate/", {"config": {"quotas": {"runs_per_minute": 0}}}, format="json"
    )
    assert invalid.status_code == 200
    assert invalid.data["valid"] is False
    assert invalid.data["errors"][0]["path"] == "quotas.runs_per_minute"

    refused = admin_client.put(
        f"{API}/config/", {"config": {"quotas": {"runs_per_minute": 12}}}, format="json"
    )
    assert refused.status_code == 400, "a change with no stated reason is refused"

    saved = admin_client.put(
        f"{API}/config/",
        {"config": {"quotas": {"runs_per_minute": 12}}, "reason": "term starts"},
        format="json",
    )
    assert saved.status_code == 201
    assert saved.data["version"] == 1

    admin_client.put(
        f"{API}/config/",
        {"config": {"quotas": {"runs_per_minute": 900}}, "reason": "load test"},
        format="json",
    )
    diff = admin_client.get(f"{API}/config/diff/?from=1&to=2")
    assert diff.data["diff"][0]["after"] == 900

    rolled = admin_client.post(
        f"{API}/config/rollback/", {"version": 1, "reason": "load test over"}, format="json"
    )
    assert rolled.status_code == 201
    tenant.refresh_from_db()
    assert quotas.limits_for(tenant)["runs_per_minute"] == 12

    history = admin_client.get(f"{API}/config/history/")
    assert [entry["version"] for entry in history.data["versions"]] == [3, 2, 1]


@override_settings(ROOT_URLCONF=__name__)
def test_the_api_exports_and_imports_yaml(admin_client, tenant):
    admin_client.put(
        f"{API}/config/",
        {"config": {"policy": {"resubmission": {"max_attempts": 3}}}, "reason": "handbook"},
        format="json",
    )

    exported = admin_client.get(f"{API}/config/export/")
    assert exported.status_code == 200
    document = yaml.safe_load(exported.content.decode())
    assert document == {"policy": {"resubmission": {"max_attempts": 3}}}

    imported = admin_client.post(
        f"{API}/config/import/",
        {
            "yaml": yaml.safe_dump({"policy": {"resubmission": {"max_attempts": 2}}}),
            "reason": "tightened",
        },
        format="json",
    )
    assert imported.status_code == 201
    assert resolve_config(tenant).policy.resubmission.max_attempts == 2


@override_settings(ROOT_URLCONF=__name__)
def test_a_reader_cannot_change_the_configuration(tenant, django_user_model):
    viewer = django_user_model.objects.create_user(username="ta", password="x")
    Membership.objects.create(tenant=tenant, user=viewer, role=Role.VIEWER)
    client = APIClient()
    client.force_authenticate(viewer)

    response = client.put(
        f"{API}/config/",
        {"config": {"quotas": {"runs_per_minute": 1}}, "reason": "curious"},
        format="json",
    )
    assert response.status_code == 403
    assert not ConfigurationVersion.objects.filter(tenant=tenant).exists()


@override_settings(ROOT_URLCONF=__name__)
def test_a_partial_change_leaves_the_rest_of_the_configuration_alone(admin_client, tenant):
    admin_client.put(
        f"{API}/config/",
        {
            "config": {
                "quotas": {"runs_per_minute": 12},
                "privacy": {"redact_pii_in_feedback": True},
            },
            "reason": "term starts",
        },
        format="json",
    )

    patched = admin_client.patch(
        f"{API}/config/",
        {"config": {"quotas": {"runs_per_minute": 30}}, "reason": "exam week"},
        format="json",
    )
    assert patched.status_code == 201
    config = resolve_config(tenant)
    assert config.quotas.runs_per_minute == 30
    assert (
        config.privacy.redact_pii_in_feedback is True
    ), "a PATCH must not silently drop the section somebody else set"

    admin_client.patch(
        f"{API}/config/",
        {
            "config": {},
            "unset": ["privacy.redact_pii_in_feedback"],
            "reason": "no longer needed",
        },
        format="json",
    )
    assert resolve_config(tenant).privacy.redact_pii_in_feedback is False
    assert tenant_payload(tenant) == {"quotas": {"runs_per_minute": 30}}
