from __future__ import annotations

import json
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.test import APIClient

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.agents.workspaces import AgentWorkspaces
from gradellm.core.exceptions import JudgeError, SandboxError
from gradellm.graders.models import SandboxProfile
from gradellm.sandbox.base import ExecResult, SandboxLimits, SandboxSession
from gradellm.sandbox.providers import session_for_assets
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tools.actions import ToolContext
from tests.test_grader_profiles import _body, _instructor

pytestmark = pytest.mark.django_db
ROOT = "/api/v1/sandbox-profiles/"
REVIEWERS = "/api/v1/graders/"


@pytest.fixture
def api(tenant):
    client = APIClient()
    user = _instructor(tenant)
    Membership.objects.filter(user=user).update(role=Role.ADMIN)
    client.force_authenticate(user=user)
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def test_managers_only_and_sandbox_assignments_are_workspace_scoped(api, tenant):
    other = Tenant.objects.create(slug="other", name="Other")
    hidden = SandboxProfile.objects.create(
        tenant=other, title="Secret", provider="docker", target="docker"
    )
    assert api.get(ROOT).json()["count"] == 0
    path = f"{ROOT}{hidden.pk}/"
    assert api.get(path).status_code == api.delete(path).status_code == 404
    assert (
        api.post(
            REVIEWERS,
            _body(sandbox_mode="isolated", sandbox_profile=str(hidden.pk)),
            format="json",
        ).status_code
        == 400
    )
    api.force_authenticate(user=_instructor(tenant, "teacher"))
    assert api.get(ROOT).status_code == 200
    assert (
        api.post(ROOT, {"title": "My runner", "provider": "docker"}, format="json").status_code
        == 403
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"cpus": "NaN"},
        {"cpus": 9},
        {"max_commands": 0},
        {"timeout_s": 3601},
        {"memory_mb": 16},
        {"target": "https://localhost"},
        {"provider": "local"},
    ],
)
def test_no_unbounded_resources_or_endpoints(api, bad):
    assert (
        api.post(ROOT, {"title": "Lab", "provider": "docker", **bad}, format="json").status_code
        == 400
    )


def test_reviewer_requires_isolated_active_configured_profile(api):
    obj = api.post(ROOT, {"title": "Lab", "provider": "docker"}, format="json").json()
    assert obj["configured"] and obj["target"] == "docker"
    path = f"{ROOT}{obj['id']}/"
    body = _body(sandbox_profile=obj["id"])
    assert api.post(REVIEWERS, body, format="json").status_code == 400
    body["sandbox_mode"] = "isolated"
    response = api.post(REVIEWERS, body, format="json")
    assert response.status_code == 201, response.content
    grader = f"{REVIEWERS}{response.json()['id']}/"
    assert api.get(grader + "preview/").json()["sandbox_title"] == "Lab"
    assert api.get(path).json()["assigned_count"] == 1
    assert api.patch(path, {"target": "replacement"}, format="json").status_code == 400
    assert api.delete(path).status_code == 400
    assert api.patch(path, {"is_active": False}, format="json").status_code == 200
    paused = api.patch(grader, {"is_active": False}, format="json")
    assert paused.status_code == 200 and not paused.json()["is_active"]
    assert paused.json()["sandbox_profile"] == obj["id"]
    assert api.patch(grader, {"is_active": True}, format="json").status_code == 400
    assert api.patch(grader, {"sandbox_profile": obj["id"]}, format="json").status_code == 400
    assert api.patch(grader, {"sandbox_profile": None}, format="json").status_code == 200
    assert api.delete(path).status_code == 204


def test_targets_fail_closed_and_require_explicit_workspaces(api, tenant, monkeypatch):
    obj = api.post(ROOT, {"title": "Private VM", "provider": "vm"}, format="json").json()
    assert not obj["configured"]
    body = _body(sandbox_mode="isolated", sandbox_profile=obj["id"])
    assert api.post(REVIEWERS, body, format="json").status_code == 400
    for driver, workspace, expected in [
        ("local", tenant.slug, False),
        ("pool", "other", False),
        ("pool", tenant.slug, True),
    ]:
        monkeypatch.setenv(
            "GRADELLM_AGENT_SANDBOX_TARGETS",
            json.dumps({"vm": {"driver": driver, "provider": "vm", "tenants": [workspace]}}),
        )
        assert api.get(ROOT).json()["results"][0]["configured"] is expected


def test_private_copy_bounds_cost_and_closes_after_failure(monkeypatch, tenant, tmp_path):
    profile = SandboxProfile.objects.create(
        tenant=tenant,
        title="Private",
        provider="docker",
        target="docker",
        timeout_s=5,
        max_commands=3,
    )
    backend = Mock()
    backend.exec.return_value = ExecResult(command="test", exit_code=0)
    parent = SandboxSession(
        "parent",
        "docker",
        str(tmp_path),
        SandboxLimits(network=True, max_commands=1, memory_mb=128),
        backend,
    )
    context = ToolContext(tenant_slug=tenant.slug, assets=(object(),))

    def create(assets, *, provider, limits, tenant_slug):
        assert tenant_slug == tenant.slug and provider == "docker" and assets == context.assets
        assert limits.memory_mb == 128 and limits.max_commands == 1 and limits.timeout_s == 5
        assert not limits.network
        return SandboxSession("child", provider, str(tmp_path), limits, backend)

    monkeypatch.setattr("gradellm.agents.workspaces.session_for_assets", create)
    with pytest.raises(RuntimeError, match="interrupted"), ExitStack() as stack:
        workspaces = AgentWorkspaces(SandboxSessionBackend(parent), context, stack)
        child = workspaces.for_reviewer("lab", "isolated", str(profile.pk)).session
        assert child.exec("test").ok
        assert parent.exec("test").exit_code == 124
        raise RuntimeError("interrupted")
    backend.destroy.assert_called_once_with(child)
    profile.is_active = False
    profile.save()
    with ExitStack() as stack, pytest.raises(JudgeError, match="unavailable"):
        AgentWorkspaces(SandboxSessionBackend(parent), context, stack).for_reviewer(
            "lab", "isolated", str(profile.pk)
        )


def test_cross_workspace_asset_refused_before_creating_session(monkeypatch, submission):
    provider = Mock()
    monkeypatch.setattr("gradellm.sandbox.base.get_sandbox", lambda _: provider)
    asset = submission.assets.first()
    with pytest.raises(SandboxError, match="unavailable"):
        session_for_assets(
            [SimpleNamespace(id=asset.id, path=asset.path, metadata={})], tenant_slug="other"
        )
    provider.create.assert_not_called()


def test_check_authorization_rate_and_redaction(api, tenant, monkeypatch, settings):
    from gradellm.graders.tasks import check_sandbox

    settings.CELERY_TASK_ALWAYS_EAGER = False
    queue = Mock()
    monkeypatch.setattr(check_sandbox, "apply_async", queue)
    obj = SandboxProfile.objects.create(
        tenant=tenant, title="Lab", provider="docker", target="docker"
    )
    path = f"{ROOT}{obj.id}/check/"
    other = Tenant.objects.create(slug="isolated", name="Isolated")
    hidden = SandboxProfile.objects.create(
        tenant=other, title="Private", provider="docker", target="docker"
    )
    assert api.post(f"{ROOT}{hidden.id}/check/", {}, format="json").status_code == 404
    assert api.post(path, {"command": "whoami"}, format="json").status_code == 400
    queue.assert_not_called()
    result = api.post(path, {}, format="json")
    assert result.status_code == 202
    check_id = result.json()["check_id"]
    args = queue.call_args.kwargs
    assert args["queue"] == "runner"
    assert args["args"][:3] == [str(tenant.pk), str(obj.pk), check_id]
    assert api.get(path, {"check_id": check_id}).json()["status"] == "pending"
    assert api.post(path, {}, format="json").status_code == 429
    monkeypatch.setattr(
        "gradellm.graders.tasks.probe", Mock(side_effect=RuntimeError("internal secret"))
    )
    check_sandbox.run(*args["args"])
    outcome = api.get(path, {"check_id": check_id}).json()
    assert outcome["status"] == "failed" and "internal secret" not in outcome["detail"]
    api.force_authenticate(user=_instructor(tenant, "reader"))
    assert api.post(path, {}, format="json").status_code == 403
    assert api.get(path, {"check_id": check_id}).status_code == 403
    queue.assert_called_once()
