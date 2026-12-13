from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from gradellm.tenancy.models import Membership, Role, Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="instructor", password="test-password")


@pytest.fixture
def client(user, tenant):
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def test_health_needs_no_authentication():
    response = APIClient().get("/api/v1/health/")
    assert response.status_code in {200, 503}
    assert set(response.json()["checks"]) >= {"database", "cache"}


def test_health_reports_the_broker_and_the_storage_readiness_does_not_gate_on():
    response = APIClient().get("/api/v1/health/")
    checks = response.json()["checks"]

    assert "broker" in checks
    assert "storage" in checks


def test_something_the_api_can_serve_without_is_degraded_rather_than_unavailable():
    from unittest.mock import patch

    with patch("gradellm.api.views._broker_check", return_value="error: no broker"):
        response = APIClient().get("/api/v1/health/")

    assert response.status_code == 200, "reads still work with no broker"
    assert response.json()["status"] == "degraded"
    assert response.json()["checks"]["broker"] == "error: no broker"


def test_capabilities_lists_what_is_installed():
    response = APIClient().get("/api/v1/capabilities/")
    assert response.status_code == 200

    payload = response.json()
    worker_names = {worker["name"] for worker in payload["workers"]}
    assert {"code.metrics", "judge.panel", "media.ocr"} <= worker_names

    judge_names = {judge["name"] for judge in payload["judges"]}
    assert "claude" in judge_names and "heuristic" in judge_names

    assert all("available" in provider for provider in payload["ocr"])
    assert "eq" in payload["rule_operators"]


def test_missing_native_speech_library_is_nonfatal(user, tenant, monkeypatch, tmp_path):
    from gradellm.media.base import stt_registry

    Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
    client = APIClient()
    client.force_authenticate(user=user)
    (tmp_path / "broken_stt.py").write_text("raise OSError('cannot load libatomic.so.1')")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(stt_registry.get("vosk"), "requires_packages", ("broken_stt",))

    response = client.get("/api/v1/capabilities/")
    assert response.status_code == 200
    vosk = next(item for item in response.json()["stt"] if item["name"] == "vosk")
    assert vosk["available"] is False
    assert vosk["reason"] == "could not load packages: broken_stt"
    config = client.get("/api/v1/configuration/config/", HTTP_X_TENANT=tenant.slug)
    assert config.status_code == 200


def test_anonymous_requests_are_rejected():
    assert APIClient().get("/api/v1/submissions/").status_code in (401, 403)


def test_interrupted_auto_evaluation_rolls_back_the_upload_and_queue_request(
    client, assignment, tenant, monkeypatch, settings
):
    from unittest.mock import Mock

    from gradellm.evaluation import services, tasks
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.submissions.models import Submission

    settings.CELERY_TASK_ALWAYS_EAGER = False
    send = Mock()
    monkeypatch.setattr(tasks.execute_run, "apply_async", send)
    queue = services.create_run

    def interrupt(**kwargs):
        run = queue(**kwargs)
        assert run.awaiting_dispatch
        raise RuntimeError("Interrupted before upload commit")

    monkeypatch.setattr(services, "create_run", interrupt)
    with pytest.raises(RuntimeError, match="Interrupted before upload commit"):
        client.post(
            "/api/v1/submissions/",
            {
                "assignment": assignment.slug,
                "auto_evaluate": True,
                "files": [{"path": "plan.md", "content": "Preserve the first result."}],
            },
            format="json",
            HTTP_X_TENANT=tenant.slug,
        )
    assert not Submission.objects.filter(tenant=tenant).exists()
    assert not EvaluationRun.objects.filter(tenant=tenant).exists()
    send.assert_not_called()


@pytest.mark.parametrize("action", ["create", "replay", "upload"])
def test_grading_entry_points_respect_the_organization_budget(
    client, tenant, submission, action
):
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.evaluation.services import create_run

    original = create_run(submission=submission)
    original.total_cost_usd = 1
    original.save()
    tenant.settings = {"daily_budget_usd": 1}
    tenant.save()
    if action == "upload":
        response = client.post(
            "/api/v1/submissions/",
            {
                "assignment": submission.assignment.slug,
                "auto_evaluate": True,
                "files": [{"path": "design.md", "content": "Use an atomic insert."}],
            },
            format="json",
            HTTP_X_TENANT=tenant.slug,
        )
        assert response.status_code == 201
        evaluation = response.json()["evaluation"]
        assert not evaluation["started"] and "budget" in evaluation["reason"]
    else:
        path = "/api/v1/runs/" if action == "create" else f"/api/v1/runs/{original.pk}/replay/"
        response = client.post(
            path, {"submission": str(submission.pk)}, format="json", HTTP_X_TENANT=tenant.slug
        )
        assert response.status_code == 429 and "budget" in response.json()["detail"]
    assert EvaluationRun.objects.filter(tenant=tenant).count() == 1


def test_replay_respects_the_last_occupied_grading_slot(client, submission, tenant):
    from gradellm.evaluation.services import create_run

    original = create_run(submission=submission)
    original.status = "aggregating"
    original.save()
    tenant.max_concurrent_runs = 1
    tenant.save()
    response = client.post(
        f"/api/v1/runs/{original.pk}/replay/", {}, format="json", HTTP_X_TENANT=tenant.slug
    )
    assert response.status_code == 400 and "in flight" in response.json()["detail"]
    assert not original.replays.exists()


def test_upload_keeps_submission_when_named_rubric_is_unavailable(client, assignment, tenant):
    response = client.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "auto_evaluate": True,
            "rubric_slug": "retired-rubric",
            "files": [{"path": "design.md", "content": "Use an atomic insert."}],
        },
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 201
    assert response.json()["submission"]["id"]
    assert response.json()["evaluation"]["started"] is False


def test_submission_gateway_ingests_and_starts_a_run(client, assignment, tenant):
    response = client.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "learner_name": "Grace Hopper",
            "files": [{"path": "main.py", "content": "def add(a, b):\n    return a + b\n"}],
            "auto_evaluate": True,
        },
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 201, response.content

    payload = response.json()
    assert payload["submission"]["asset_count"] == 1
    assert payload["submission"]["assets"][0]["kind"] == "source_code"
    assert payload["submission"]["assets"][0]["language"] == "python"
    assert payload["evaluation"]["started"] is True

    run_id = payload["evaluation"]["run_id"]
    run = client.get(f"/api/v1/runs/{run_id}/", HTTP_X_TENANT=tenant.slug).json()
    assert run["status"] in ("completed", "needs_review")
    assert run["grade"]["max_points"] > 0


def test_run_exposes_plan_evidence_timeline_and_report(client, submission, rubric, tenant):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    headers = {"HTTP_X_TENANT": tenant.slug}

    plan = client.get(f"/api/v1/runs/{run.id}/plan/", **headers).json()
    assert plan["step_count"] > 0

    evidence = client.get(f"/api/v1/runs/{run.id}/evidence/", **headers).json()
    assert evidence["count"] > 0

    timeline = client.get(f"/api/v1/runs/{run.id}/timeline/", **headers).json()
    assert timeline and "producer" in timeline[0]

    report = client.get(f"/api/v1/runs/{run.id}/report/", **headers).json()
    assert report["summary"]
    assert report["body"]["grade"]["max_points"] > 0

    arena = client.get(f"/api/v1/runs/{run.id}/judge-arena/", **headers).json()
    assert "criteria" in arena and "mean_spread" in arena


def test_tenant_isolation_hides_other_tenants_data(client, submission, tenant, user):
    other = Tenant.objects.create(slug="other-uni", name="Other University")
    Membership.objects.create(tenant=other, user=user, role=Role.INSTRUCTOR)

    ours = client.get("/api/v1/submissions/", HTTP_X_TENANT=tenant.slug).json()
    theirs = client.get("/api/v1/submissions/", HTTP_X_TENANT=other.slug).json()

    assert ours["count"] == 1
    assert theirs["count"] == 0


def test_header_for_a_tenant_you_do_not_belong_to_is_refused(client, user):
    Tenant.objects.create(slug="stranger", name="Stranger University")
    response = client.get("/api/v1/submissions/", HTTP_X_TENANT="stranger")
    assert response.status_code == 403


def test_used_rubric_cannot_be_edited_in_place(client, submission, rubric, tenant):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    run_evaluation(create_run(submission=submission, rubric=rubric))

    response = client.patch(
        f"/api/v1/rubrics/{rubric.id}/",
        {"title": "Edited after grading"},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 400
    assert "new version" in str(response.content)


def test_rubric_versioning_deep_copies_criteria(client, rubric, tenant):
    response = client.post(
        f"/api/v1/rubrics/{rubric.id}/versions/",
        {"title": "Software project rubric v2"},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 201

    payload = response.json()
    assert payload["version"] == rubric.version + 1
    assert len(payload["criteria"]) == rubric.criteria.count()
    assert payload["fingerprint"]


def test_rule_set_dry_run(client, tenant):
    from gradellm.rules.models import RuleSet

    rule_set = RuleSet.objects.create(
        tenant=tenant,
        slug="check",
        title="Check",
        source="- id: has_readme\n  assert: {fact: files, contains: README.md}\n",
    )
    response = client.post(
        f"/api/v1/rule-sets/{rule_set.id}/dry_run/",
        {"facts": {"files": ["README.md", "main.py"]}},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 200
    assert response.json()["results"][0]["passed"] is True


def test_rule_preview_checks_unsaved_source_without_writing(client, tenant):
    from gradellm.rules.models import RuleSet

    source = (
        "- id: has_readme\n"
        "  assert: {fact: files, contains: README.md}\n"
        "  message: Missing README\n"
        "  success_message: Found README\n"
    )
    count = RuleSet.objects.filter(tenant=tenant).count()
    for files, expected in [(["README.md"], "Found README"), ([], "Missing README")]:
        response = client.post(
            "/api/v1/rule-sets/preview/",
            {"source": source, "facts": {"files": files}},
            format="json",
            HTTP_X_TENANT=tenant.slug,
        )
        assert response.status_code == 200
        assert response.json()["results"][0]["message"] == expected
    assert RuleSet.objects.filter(tenant=tenant).count() == count
    response = client.post(
        "/api/v1/rule-sets/preview/",
        {"source": "- [", "facts": {}},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 400


def test_malformed_rule_set_is_rejected_by_the_api(client, tenant):
    response = client.post(
        "/api/v1/rule-sets/",
        {"slug": "bad", "title": "Bad", "source": "- missing_id: true"},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 400


def test_review_queue_orders_by_ascending_confidence(client, submission, rubric, tenant):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run
    from gradellm.scoring.models import Grade

    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    Grade.objects.filter(run=run).update(needs_human_review=True, confidence=0.3)

    queue = client.get("/api/v1/review-queue/", HTTP_X_TENANT=tenant.slug).json()
    assert len(queue) == 1
    assert queue[0]["run_id"] == str(run.id)


def test_override_endpoint_updates_the_grade(client, submission, rubric, tenant):
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    run = run_evaluation(create_run(submission=submission, rubric=rubric))
    before = run.grade.total_points

    response = client.post(
        f"/api/v1/runs/{run.id}/override/",
        {"criterion": "quality", "points": 35, "reason": "Verified manually."},
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )
    assert response.status_code == 200
    assert response.json()["grade"]["total_points"] != before


def test_api_key_authenticates_and_binds_a_tenant(tenant, assignment):
    from gradellm.tenancy.services import issue_api_key

    _, raw = issue_api_key(tenant=tenant, name="telegram-bot", scopes=["*"])
    api = APIClient()

    response = api.post(
        "/api/v1/submissions/",
        {
            "assignment": assignment.slug,
            "files": [{"path": "a.py", "content": "x = 1\n"}],
            "auto_evaluate": False,
        },
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {raw}",
    )
    assert response.status_code == 201, response.content
    assert response.json()["submission"]["assignment"] == str(assignment.id)


def test_revoked_api_key_is_refused(tenant):
    from django.utils import timezone

    from gradellm.tenancy.services import issue_api_key

    record, raw = issue_api_key(tenant=tenant, name="old-key")
    record.revoked_at = timezone.now()
    record.save(update_fields=["revoked_at"])

    response = APIClient().get("/api/v1/submissions/", HTTP_AUTHORIZATION=f"Bearer {raw}")
    assert response.status_code in (401, 403)


def test_openapi_schema_is_generated():
    response = APIClient().get("/api/schema/")
    assert response.status_code == 200


def test_liveness_does_not_touch_the_database(monkeypatch):
    from django.db import connection

    def explode(*args, **kwargs):
        raise AssertionError("liveness must not query the database")

    monkeypatch.setattr(connection, "cursor", explode)

    response = APIClient().get("/api/v1/health/live/")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_a_database_it_cannot_reach_takes_the_pod_out_of_rotation():
    from unittest.mock import patch

    with patch("django.db.connection.cursor", side_effect=RuntimeError("postgres is down")):
        response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "postgres is down" in response.json()["checks"]["database"]


def test_a_cache_outage_is_degraded_rather_than_a_full_outage():
    from unittest.mock import patch

    with patch("django.core.cache.cache.set", side_effect=RuntimeError("redis is down")):
        response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 200, (
        "every pod going NotReady together turns a Redis blip into an API outage, "
        "and the reads that do not need Redis stop being served"
    )
    assert response.json()["status"] == "degraded"
    assert "redis is down" in response.json()["checks"]["cache"]


def test_readiness_round_trips_the_cache_rather_than_just_connecting():
    from unittest.mock import patch

    with patch("django.core.cache.cache.get", return_value=None):
        response = APIClient().get("/api/v1/health/ready/")

    assert "readback failed" in response.json()["checks"]["cache"]


def test_readiness_passes_when_dependencies_are_healthy():
    response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 200
    assert response.json()["checks"] == {"database": "ok", "cache": "ok"}


def test_readiness_does_not_touch_object_storage_on_every_probe():
    from unittest.mock import patch

    with patch("gradellm.api.views._storage_check") as probe:
        APIClient().get("/api/v1/health/ready/")

    assert not probe.called, (
        "a probe every few seconds per replica is a write to the object store "
        "every few seconds per replica"
    )


def test_queue_filters_active_or_finished_runs(client, submission, tenant):
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.evaluation.services import create_run

    queued = create_run(submission=submission)
    finished = create_run(submission=submission)
    EvaluationRun.objects.filter(pk=finished.pk).update(status="completed")
    for flag, expected in [("true", queued), ("false", finished)]:
        res = client.get("/api/v1/runs/?active=" + flag, HTTP_X_TENANT=tenant.slug)
        assert res.status_code == 200
        assert [row["id"] for row in res.json()["results"]] == [str(expected.pk)]
    assert (
        client.get("/api/v1/runs/?active=invalid", HTTP_X_TENANT=tenant.slug).status_code == 400
    )
