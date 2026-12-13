from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.graders.models import GraderProfile, WorkspaceExtension
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db

BRIEF = (
    "You review commit history for hygiene: atomic commits, messages that say "
    "why rather than what, and no secrets committed and later removed."
)


def _instructor(tenant, username="grader-author"):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    return user


@pytest.fixture
def api(tenant):
    client = APIClient()
    client.force_authenticate(user=_instructor(tenant))
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def _body(**extra):
    return {
        "slug": "commit-hygiene",
        "title": "Commit hygiene",
        "description": "Reviews the commit history. Use for anything about process or git.",
        "brief": BRIEF,
        "skills": ["read", "execute"],
        "triggers": ["commit", "history", "git"],
        **extra,
    }


def test_a_profile_can_be_created(api, tenant):
    response = api.post("/api/v1/graders/", _body(), format="json")

    assert response.status_code == 201, response.content
    assert GraderProfile.objects.filter(tenant=tenant, slug="commit-hygiene").exists()
    assert response.json()["sandbox_mode"] == "shared"
    assert response.json()["harness"] == "standard"
    assert response.json()["tool_allowlist"] is None
    assert response.json()["model_call_limit"] is None


def test_profile_tool_choices_persist_in_preview_and_audit(api, tenant):
    settings = {
        "harness": "focused",
        "sandbox_mode": "isolated",
        "tool_allowlist": ["read_file", "run_tests"],
    }
    response = api.post("/api/v1/graders/", _body(**settings), format="json")
    assert response.status_code == 201, response.content
    url = f"/api/v1/graders/{response.json()['id']}/"
    audit = AuditLog.objects.get(tenant=tenant, action="grader.profile.created")
    for data in [
        response.json(),
        api.get(url).json(),
        api.get(url + "preview/").json(),
        audit.payload,
    ]:
        assert all(data[name] == value for name, value in settings.items())
        assert set(data["tools"]) == {"read_file", "run_tests"}
        assert data["risk"] == "elevated"
        assert data["model_call_limit"] == 3

    changed = api.patch(url, {"tool_allowlist": [], "harness": "standard"}, format="json")
    assert changed.status_code == 200
    assert changed.json()["tools"] == []
    preview = api.get(url + "preview/").json()
    assert preview["model_call_limit"] is None
    assert preview["tool_allowlist"] == preview["tools"] == []
    assert preview["risk"] == "none"
    assert preview["sandbox_mode"] == "isolated"
    assert (
        AuditLog.objects.get(tenant=tenant, action="grader.profile.updated").payload["tools"]
        == []
    )
    restored = api.patch(url, {"tool_allowlist": None}, format="json")
    assert "run_command" in restored.json()["tools"]
    assert api.delete(url).status_code == 204
    deleted = AuditLog.objects.get(tenant=tenant, action="grader.profile.deleted").payload
    assert deleted["tool_allowlist"] is None
    assert deleted["tools"] == restored.json()["tools"]


def test_default_read_skill_can_be_narrowed_but_never_expanded(api, tenant):
    created = api.post("/api/v1/graders/", _body(skills=[]), format="json").json()
    assert "read_file" in created["tools"]
    assert "run_command" not in created["tools"]
    url = f"/api/v1/graders/{created['id']}/"
    result = api.patch(url, {"tool_allowlist": ["grep", "grep"]}, format="json")
    assert result.json()["tools"] == result.json()["tool_allowlist"] == ["grep"]
    profile = GraderProfile.objects.get(tenant=tenant)
    profile.tool_allowlist = ["run_command", "grep", "unknown"]
    assert profile.tool_names() == ("grep",)
    assert not profile.grants_execution


@pytest.mark.parametrize(
    "field,value",
    [
        ("harness", "unrestricted"),
        ("sandbox_mode", "host"),
        ("tool_allowlist", ["write_file"]),
        ("tool_allowlist", ["task"]),
        ("tool_allowlist", ["not_a_tool"]),
        ("tool_allowlist", ["read_file", None]),
        ("tool_allowlist", "read_file"),
        ("tool_allowlist", {"read_file": True}),
    ],
)
def test_invalid_profile_controls_are_refused(api, field, value):
    response = api.post("/api/v1/graders/", _body(**{field: value}), format="json")
    assert response.status_code == 400, response.content
    assert field in response.json()


def test_patch_validates_the_combination_of_old_and_new_grants(api):
    body = _body(tool_allowlist=["run_tests"])
    created = api.post("/api/v1/graders/", body, format="json").json()
    url = f"/api/v1/graders/{created['id']}/"
    for patch in [{"skills": ["read"]}, {"tool_allowlist": ["write_probe_test"]}]:
        response = api.patch(url, patch, format="json")
        assert response.status_code == 400
        assert "tool_allowlist" in response.json()
    assert api.get(url).json()["tools"] == ["run_tests"]
    patch = {"skills": ["read"], "tool_allowlist": ["ls"]}
    assert api.patch(url, patch, format="json").json()["tools"] == ["ls"]


def test_read_only_removes_execution_writes_and_visual_tools(api, tenant):
    skills = ["read", "inspect", "execute", "browser", "desktop", "edit", "probe"]
    created = api.post("/api/v1/graders/", _body(skills=skills), format="json").json()
    assert created["risk"] == "high"
    url = f"/api/v1/graders/{created['id']}/"
    response = api.patch(url, {"sandbox_mode": "read_only"}, format="json")
    allowed = {
        "ls",
        "glob",
        "grep",
        "read_file",
        "list_assets",
        "read_criterion",
        "inspect_asset",
        "read_evidence",
    }
    for data in [response.json(), api.get(url + "preview/").json()]:
        assert set(data["tools"]) == allowed
        assert data["risk"] == "none"
    assert not GraderProfile.objects.get(tenant=tenant).grants_execution
    patch = {"tool_allowlist": ["read_file", "run_tests", "write_file"]}
    limited = api.patch(url, patch, format="json").json()
    assert limited["tools"] == ["read_file"]
    assert limited["risk"] == "none"


def test_read_only_extensions_respect_workspace_assignment_and_revocation(api, tenant):
    other = Tenant.objects.create(slug="other-review", name="Other")
    remote = WorkspaceExtension.objects.create(
        tenant=tenant, title="Reference", kind="mcp", description="Course policy"
    )
    local = WorkspaceExtension.objects.create(
        tenant=tenant, title="Checklist", kind="skill", description="Check terms"
    )
    foreign = WorkspaceExtension.objects.create(
        tenant=other, title="Reference", kind="mcp", description="Other course"
    )
    body = _body(
        skills=["read", remote.name, local.name],
        tool_allowlist=[remote.tool, local.tool],
        sandbox_mode="read_only",
    )
    created = api.post("/api/v1/graders/", body, format="json").json()
    assert set(created["tools"]) == {remote.tool, local.tool}
    assert created["risk"] == "elevated"
    url = f"/api/v1/graders/{created['id']}/"
    for patch in [
        {"tool_allowlist": [foreign.tool]},
        {"skills": ["read", foreign.name], "tool_allowlist": [foreign.tool]},
    ]:
        assert api.patch(url, patch, format="json").status_code == 400
    restricted = api.patch(url, {"tool_allowlist": [local.tool]}, format="json").json()
    assert restricted["risk"] == "none"
    assert api.get(url + "preview/").json()["tools"] == [local.tool]
    remote.is_active = False
    remote.save()
    assert api.patch(url, {"tool_allowlist": None}, format="json").status_code == 400
    local.is_active = False
    local.save()
    assert api.patch(url, {"title": "Updated name"}, format="json").status_code == 200
    assert api.get(url).json()["tools"] == []
    assert api.get(url + "preview/").json()["tools"] == []
    assert GraderProfile.objects.get(tenant=tenant).tool_names() == ()


def test_profile_controls_do_not_change_role_or_tenant_boundaries(api, tenant):
    other = Tenant.objects.create(slug="other-graders", name="Other")
    foreign = GraderProfile.objects.create(tenant=other, **_body())
    created = api.post("/api/v1/graders/", _body(), format="json").json()
    payload = {"tool_allowlist": None, "harness": "focused"}
    url = f"/api/v1/graders/{foreign.pk}/"
    assert api.patch(url, payload, format="json").status_code == 404
    assert api.get(url + "preview/").status_code == 404
    url = f"/api/v1/graders/{created['id']}/"
    Membership.objects.filter(tenant=tenant).update(role=Role.GRADER)
    assert api.get(url + "preview/").status_code == 200
    assert api.patch(url, payload, format="json").status_code == 403
    Membership.objects.filter(tenant=tenant).update(role=Role.STUDENT)
    assert api.get(url + "preview/").status_code == 403


def test_the_response_says_which_tools_the_skills_amount_to(api):
    body = api.post("/api/v1/graders/", _body(), format="json").json()

    assert "run_command" in body["tools"]
    assert "read_file" in body["tools"]
    assert body["risk"] == "elevated"


def test_a_read_only_profile_carries_no_risk(api):
    body = api.post(
        "/api/v1/graders/", _body(slug="reader", skills=["read"]), format="json"
    ).json()

    assert body["risk"] == "none"
    assert "run_command" not in body["tools"]


def test_an_unknown_skill_is_refused_by_name(api):
    response = api.post("/api/v1/graders/", _body(skills=["read", "sudo"]), format="json")

    assert response.status_code == 400
    assert "sudo" in response.content.decode()


def test_a_skill_without_its_prerequisite_is_refused(api):
    response = api.post("/api/v1/graders/", _body(skills=["read", "probe"]), format="json")

    assert response.status_code == 400
    assert "execute" in response.content.decode()


def test_a_brief_too_short_to_steer_a_model_is_refused(api):
    response = api.post("/api/v1/graders/", _body(brief="Check the code."), format="json")

    assert response.status_code == 400
    assert "brief" in response.json()


def test_a_step_budget_above_the_ceiling_is_refused(api):
    response = api.post("/api/v1/graders/", _body(max_steps=500), format="json")

    assert response.status_code == 400
    assert "80" in response.content.decode()


def test_two_profiles_cannot_share_a_slug(api):
    api.post("/api/v1/graders/", _body(), format="json")

    response = api.post("/api/v1/graders/", _body(title="Another"), format="json")

    assert response.status_code == 400
    assert "already has a reviewer" in response.content.decode()


def test_another_tenant_s_profiles_are_not_visible(api, tenant):
    other = Tenant.objects.create(slug="rival-graders", name="Rival")
    GraderProfile.objects.create(
        tenant=other, slug="theirs", title="Theirs", description="x", brief=BRIEF
    )

    slugs = {row["slug"] for row in api.get("/api/v1/graders/").json()["results"]}
    assert "theirs" not in slugs


def test_reading_profiles_does_not_grant_writing_them(api, tenant):
    client = APIClient()
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username="a-grader", password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.GRADER)
    client.force_authenticate(user=user)
    client.credentials(HTTP_X_TENANT=tenant.slug)

    assert client.get("/api/v1/graders/").status_code == 200
    assert client.post("/api/v1/graders/", _body(), format="json").status_code == 403


def test_defining_a_reviewer_is_audited_with_what_it_may_do(api, tenant):
    api.post("/api/v1/graders/", _body(), format="json")

    entry = AuditLog.objects.get(tenant=tenant, action="grader.profile.created")
    assert entry.payload["skills"] == ["read", "execute"]
    assert entry.payload["risk"] == "elevated"


def test_the_preview_shows_the_prompt_the_agent_would_actually_get(api):
    created = api.post("/api/v1/graders/", _body(), format="json").json()

    body = api.get(f"/api/v1/graders/{created['id']}/preview/").json()

    assert BRIEF in body["system_prompt"]
    assert "honest gap" in body["system_prompt"]
    assert "run_command" in body["tools"]


def test_a_profile_with_no_triggers_says_it_runs_only_when_named(api):
    created = api.post("/api/v1/graders/", _body(triggers=[]), format="json").json()

    body = api.get(f"/api/v1/graders/{created['id']}/preview/").json()

    assert body["runs_when"] == "only when a rubric names it"


def test_the_skill_catalogue_comes_from_the_table_that_grants_them(api):
    body = api.get("/api/v1/skills/").json()

    by_name = {skill["name"]: skill for skill in body["skills"]}
    assert by_name["execute"]["risk"] == "elevated"
    assert by_name["probe"]["requires"] == ["execute"]
    assert {p["slug"] for p in body["built_in"]} >= {"correctness", "security"}


def test_a_stored_profile_becomes_a_specialist_indistinguishable_from_a_built_in(tenant):
    from gradellm.agents.subagents import SPECIALISTS, from_profile

    profile = GraderProfile.objects.create(
        tenant=tenant,
        slug="commit-hygiene",
        title="Commit hygiene",
        description="Reviews the commit history.",
        brief=BRIEF,
        skills=["read", "execute", "probe"],
        triggers=["commit"],
    )

    specialist = from_profile(profile)

    assert type(specialist) is type(SPECIALISTS[0])
    assert specialist.grants_execution is True
    assert specialist.grants_probe_writes is True
    assert "honest gap" in specialist.system_prompt


def test_a_tenant_profile_is_offered_alongside_the_built_ins(tenant):
    from gradellm.agents.subagents import select_specialists

    GraderProfile.objects.create(
        tenant=tenant,
        slug="commit-hygiene",
        title="Commit hygiene",
        description="Reviews the commit history.",
        brief=BRIEF,
        triggers=["commit"],
    )

    chosen = select_specialists("Are the commits atomic?", tenant=tenant)

    assert "commit-hygiene" in {s.name for s in chosen}


def test_a_profile_can_replace_a_built_in_of_the_same_name(tenant):
    from gradellm.agents.subagents import select_specialists

    GraderProfile.objects.create(
        tenant=tenant,
        slug="security",
        title="Our security review",
        description="Ours.",
        brief=BRIEF,
        triggers=["secur"],
    )

    chosen = select_specialists("Is the input validated securely?", tenant=tenant)
    named = [s for s in chosen if s.name == "security"]

    assert len(named) == 1, "the built-in and the profile were both offered"
    assert named[0].brief == BRIEF


def test_an_inactive_profile_is_not_offered(tenant):
    from gradellm.agents.subagents import select_specialists

    GraderProfile.objects.create(
        tenant=tenant,
        slug="paused",
        title="Paused",
        description="x",
        brief=BRIEF,
        triggers=["commit"],
        is_active=False,
    )

    chosen = select_specialists("Are the commits atomic?", tenant=tenant)

    assert "paused" not in {s.name for s in chosen}


def test_without_a_tenant_only_the_built_ins_are_offered(tenant):
    from gradellm.agents.subagents import SPECIALISTS, select_specialists

    GraderProfile.objects.create(
        tenant=tenant,
        slug="mine",
        title="Mine",
        description="x",
        brief=BRIEF,
        triggers=["test"],
    )

    chosen = select_specialists("Are the tests meaningful?")

    assert {s.name for s in chosen} <= {s.name for s in SPECIALISTS}


def test_a_custom_team_is_validated_scoped_and_selected(
    api, tenant, assignment, rubric, submission
):
    from gradellm.agents.subagents import from_profile
    from gradellm.configuration.services import save_configuration, validate_change
    from gradellm.evaluation.services import create_run

    team = {
        "enabled": True,
        "lead_profile": "commit-hygiene",
        "subagents": ["security"],
        "max_steps": 14,
        "max_reflections": 0,
    }
    assert not validate_change(tenant, {"agents": team}).valid
    body = _body(skills=["read", "browser"])
    assert api.post("/api/v1/graders/", body, format="json").status_code == 201
    profile = GraderProfile.objects.get(tenant=tenant)
    spec = from_profile(profile)
    assert "test_browser" in spec.tool_names() and "desktop" not in spec.tool_names()
    assert validate_change(tenant, {"agents": team}).valid
    assert not validate_change(tenant, {"agents": {**team, "subagents": [profile.slug]}}).valid
    save_configuration(tenant, {"agents": team})
    run = create_run(
        submission=submission,
        rubric=rubric,
        options={"worker_config": {"agent.langgraph": {"team": {"max_steps": 80}}}},
    )
    agent = run.options["worker_config"]["agent.langgraph"]
    assert agent["langgraph"] is True
    assert agent["team"] == team


@pytest.mark.parametrize(
    "skill,expected",
    [
        ("python_outline", "def submit"),
        ("table_quality", "1 blank cell"),
        ("api_contract", "POST /grades"),
        ("json_shape", "score · 2/3"),
        ("package_inventory", "react"),
        ("document_outline", "H3 · Queue"),
        ("notebook_review", "Cell 2"),
        ("html_accessibility", "Line 3"),
    ],
)
def test_inspector_preview_is_the_tool_a_profile_actually_receives(
    api, tenant, skill, expected
):
    from types import SimpleNamespace

    from gradellm.agents.subagents import build_subagents, from_profile
    from gradellm.tools.actions import ToolContext
    from gradellm.workers.base import AssetView

    catalog = api.get("/api/v1/skills/").json()
    plugin = next(p for p in catalog["inspectors"] if p["name"] == skill)
    data = {"text": plugin["sample"], "skill": skill}
    result = api.post("/api/v1/skills/preview/", data, format="json")
    assert result.status_code == 200, result.content
    assert expected in "\n".join(result.json()["findings"])
    created = api.post("/api/v1/graders/", _body(skills=["read", skill]), format="json")
    assert created.status_code == 201
    assert plugin["tool"] in created.json()["tools"]
    assert created.json()["risk"] == "none"
    profile = GraderProfile.objects.get(tenant=tenant)
    other = GraderProfile(tenant=tenant, slug="other", skills=["read"])
    context = ToolContext(
        assets=(
            AssetView(
                "1",
                plugin["filename"],
                "text",
                "text/plain",
                "",
                len(data["text"]),
                "hash",
                {},
                {},
                text=data["text"],
            ),
        )
    )
    backend = SimpleNamespace(session=None, transcript=[])

    def record(name, params, output, ok=True):
        backend.transcript.append((name, ok))
        return output

    backend.record = record
    from gradellm.agents.tools import build_sandbox_tools

    assert plugin["tool"] not in [t.name for t in build_sandbox_tools(backend, context)]
    assigned, unassigned = build_subagents(
        backend, [from_profile(profile), from_profile(other)], context=context
    )
    tool = next(t for t in assigned["tools"] if t.name == plugin["tool"])
    assert all(t.name not in {plugin["tool"], "run_command"} for t in unassigned["tools"])
    assert tool.invoke({"path": plugin["filename"]}) == "\n".join(result.json()["findings"])
    assert "exact path" in tool.invoke({"path": "../" + plugin["filename"]})
    assert backend.transcript == [(plugin["tool"], True), (plugin["tool"], False)]


@pytest.mark.parametrize(
    "skill,text",
    [
        ("execute", "who"),
        ("read", "text"),
        ("table_quality", "a" * 65537),
        ("json_shape", "{"),
        ("json_shape", 1234),
        ("html_accessibility", "<![invalid]>"),
        ("api_contract", "{}"),
        ("notebook_review", '{"cells":"bad"}'),
        ("package_inventory", '{"scripts":0}'),
        ("python_outline", "    "),
        ("table_quality", "界" * 25000),
    ],
)
def test_preview_accepts_only_bounded_read_only_inspections(api, skill, text):
    response = api.post(
        "/api/v1/skills/preview/", {"skill": skill, "text": text}, format="json"
    )
    assert response.status_code == 400


def test_preview_is_not_public_or_a_learner_tool(api, tenant):
    endpoint = "/api/v1/skills/preview/"
    assert APIClient().post(endpoint, {}).status_code in (401, 403)
    Membership.objects.filter(tenant=tenant).update(role=Role.STUDENT)
    assert (
        api.post(endpoint, {"skill": "table_quality", "text": "a,b"}, format="json").status_code
        == 403
    )
