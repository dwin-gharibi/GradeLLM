from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from rest_framework.test import APIClient

from gradellm.agents.subagents import build_subagents, from_profile
from gradellm.graders.models import GraderProfile, WorkspaceExtension
from gradellm.integrations import egress
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant
from gradellm.tools.actions import ToolContext
from gradellm.workers.base import AssetView

pytestmark = pytest.mark.django_db
URL = "/api/v1/extensions/"
PROFILE = "/api/v1/graders/"
PREVIEW = "/api/v1/skills/preview/"
ENDPOINT = "https://docs.example.com/mcp"
SKILL = {
    "title": "Coverage",
    "kind": "skill",
    "description": "Find important terms.",
    "terms": ["join", "Queue"],
    "sample": "Queue here",
    "instructions": "Give the instructor one quotation for every term.",
}
PLUGIN = {
    "title": "Records",
    "kind": "plugin",
    "description": "Review a package.",
    "checks": ["package_inventory", "json_shape"],
    "sample": '{"scripts":{}}',
}
REMOTE = {
    "title": "Docs",
    "kind": "mcp",
    "description": "Read course documentation.",
    "endpoint": ENDPOINT,
    "remote_tool": "reference",
    "token": "fixture-key",
    "arguments": {"chapter": 2},
}


@pytest.fixture
def client(tenant, django_user_model):
    user = django_user_model.objects.create_user(username="extension-owner")
    Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)
    api = APIClient()
    api.force_authenticate(user=user)
    api.credentials(HTTP_X_TENANT=tenant.slug)
    return api


def body(name):
    return {
        "title": "Reviewer",
        "slug": "reviewer",
        "skills": ["read", name],
        "description": "Verify the source.",
        "brief": "Use the configured tool and report findings with exact supporting evidence.",
    }


def tool_for(tenant, config, log):
    profile = GraderProfile.objects.get(tenant=tenant)
    text = config.get("sample", "sensitive submission contents")
    asset = AssetView(
        "1", "file.txt", "text", "text/plain", "", len(text), "hash", {}, {}, text=text
    )
    ctx = ToolContext(tenant_slug=tenant.slug, assets=(asset,))

    def record(name, params, output, ok=True):
        log.append((name, ok))
        return output

    backend = SimpleNamespace(session=None, transcript=[], record=record)
    tools = build_subagents(backend, [from_profile(profile)], context=ctx)[0]["tools"]
    return next((t for t in tools if t.name.startswith(("inspect_custom_", "mcp_"))), None)


@pytest.mark.parametrize("config", [SKILL, PLUGIN])
def test_custom_inspections_are_editable_assignable_and_pausable(client, tenant, config):
    response = client.post(URL, config, format="json")
    assert response.status_code == 201, response.content
    created = response.json()
    detail = URL + created["id"] + "/"
    preview = {"skill": created["name"], "text": config["sample"]}
    findings = client.post(PREVIEW, preview, format="json").json()["findings"]
    assert ("Missing · join" if config == SKILL else "JSON structure · Root type") in "\n".join(
        findings
    )
    assert client.post(PROFILE, body(created["name"]), format="json").status_code == 201
    assert client.post(URL, config, format="json").status_code == 400
    assert client.delete(detail).status_code == 400
    profile = GraderProfile.objects.get(tenant=tenant)
    prompt_url = PROFILE + str(profile.pk) + "/preview/"
    prompt = client.get(prompt_url).json()
    assert created["tool"] in prompt["tools"]
    assert prompt["system_prompt"] == from_profile(profile).system_prompt
    if config == SKILL:
        assert config["instructions"] in prompt["system_prompt"]
    log = []
    assert tool_for(tenant, config, log).invoke({"path": "file.txt"}) == "\n".join(findings)
    assert log == [(created["tool"], True)]
    patch = {"terms": ["here"]} if config == SKILL else {"checks": ["json_shape"]}
    assert client.patch(detail, patch, format="json").status_code == 200
    assert client.post(PREVIEW, preview, format="json").json()["findings"] != findings
    assert client.patch(detail, {"is_active": False}, format="json").status_code == 200
    assert tool_for(tenant, config, []) is None
    paused = client.get(prompt_url).json()
    assert created["tool"] not in paused["tools"]
    assert SKILL["instructions"] not in paused["system_prompt"]
    assert client.post(PREVIEW, preview, format="json").status_code == 400
    GraderProfile.objects.get(tenant=tenant).delete()
    assert client.delete(detail).status_code == 204
    assert (
        AuditLog.objects.filter(tenant=tenant, action__startswith="grader.extension.").count()
        == 4
    )


def test_workspace_boundaries_and_permissions(client, tenant):
    created = client.post(URL, SKILL, format="json").json()
    other = Tenant.objects.create(name="Other", slug="other")
    member = Membership.objects.get(tenant=tenant)
    Membership.objects.create(user=member.user, tenant=other, role=Role.OWNER)
    client.credentials(HTTP_X_TENANT=other.slug)
    assert client.get(URL).json() == []
    assert (
        client.patch(URL + created["id"] + "/", {"title": "Other"}, format="json").status_code
        == 404
    )
    assert client.post(PROFILE, body(created["name"]), format="json").status_code == 400
    assert (
        client.post(
            PREVIEW, {"skill": created["name"], "text": "queue"}, format="json"
        ).status_code
        == 400
    )
    assert created["tool"] not in client.get("/api/v1/tools/").content.decode()
    client.credentials(HTTP_X_TENANT=tenant.slug)
    member.role = Role.INSTRUCTOR
    member.save()
    assert client.get(URL).status_code == 403
    assert client.post(URL, PLUGIN, format="json").status_code == 403
    assert (
        client.post(URL + "discover/", {"endpoint": ENDPOINT}, format="json").status_code == 403
    )
    assert client.post(PROFILE, body(created["name"]), format="json").status_code == 201


def test_term_modes_and_draft_preview_match_persisted_inspection(client):
    config = {
        **SKILL,
        "match_mode": "whole_word",
        "case_sensitive": True,
        "terms": ["Queue", "queue", "C++", "آزمون"],
        "avoid_terms": ["todo", "debug"],
        "sample": "Queueing queue_queue\nQueue C++ آزمون‌ها\nTODO todo todo",
    }
    draft = client.post(URL + "preview/", config, format="json")
    assert draft.status_code == 200, draft.content
    assert not WorkspaceExtension.objects.exists()
    expected = [
        "Line 2 · Queue · 1 found",
        "Missing · queue",
        "Line 2 · C++ · 1 found",
        "Line 2 · آزمون · 1 found",
        "Avoid · Line 3 · todo · 2 found",
        "Absent as requested · debug",
    ]
    assert draft.json()["findings"] == expected
    saved = client.post(URL, config, format="json").json()
    preview = {"skill": saved["name"], "text": config["sample"]}
    assert client.post(PREVIEW, preview, format="json").json()["findings"] == expected
    detail = URL + saved["id"] + "/"
    assert client.patch(detail, {"case_sensitive": False}, format="json").status_code == 400
    assert (
        client.patch(detail, {"terms": [], "case_sensitive": False}, format="json").status_code
        == 200
    )
    assert (
        client.post(PREVIEW, preview, format="json").json()["findings"][0].endswith("3 found")
    )


def test_combined_inspection_rechecks_grants_and_pauses_dependents(client, tenant):
    skill = client.post(URL, SKILL, format="json").json()
    skill_url = URL + skill["id"] + "/"
    config = {**PLUGIN, "checks": [skill["name"], "json_shape"]}
    assert client.post(URL + "preview/", config, format="json").status_code == 200
    assert WorkspaceExtension.objects.count() == 1
    plugin = client.post(URL, config, format="json").json()
    plugin_url = URL + plugin["id"] + "/"
    assert client.post(PROFILE, body(plugin["name"]), format="json").status_code == 201
    log = []
    tool = tool_for(tenant, config, log)
    result = tool.invoke({"path": "file.txt"})
    assert result.startswith("Coverage · Missing · join")
    assert "JSON structure · Root type" in result
    assert skill["tool"] not in GraderProfile.objects.get(tenant=tenant).tool_names()
    assert client.patch(skill_url, {"terms": ["scripts"]}, format="json").status_code == 200
    assert "Coverage · Line 1 · scripts" in tool.invoke({"path": "file.txt"})
    assert client.patch(skill_url, {"is_active": False}, format="json").status_code == 200
    assert client.get(plugin_url).json()["is_active"] is False
    assert "unavailable" in tool.invoke({"path": "file.txt"})
    assert log[-1][1] is False
    assert tool_for(tenant, config, []) is None
    assert client.patch(plugin_url, {"is_active": True}, format="json").status_code == 400
    assert client.delete(skill_url).status_code == 400
    assert client.patch(skill_url, {"is_active": True}, format="json").status_code == 200
    assert client.get(plugin_url).json()["is_active"] is False
    assert client.patch(plugin_url, {"is_active": True}, format="json").status_code == 200
    assert (
        client.patch(plugin_url, {"checks": ["json_shape"]}, format="json").status_code == 200
    )
    assert client.delete(skill_url).status_code == 204


def test_plugin_cannot_resolve_cross_workspace_nested_or_remote_references(client, tenant):
    foreign = WorkspaceExtension.objects.create(
        tenant=Tenant.objects.create(name="Other", slug="foreign-skill"), **SKILL
    )
    plugin = WorkspaceExtension.objects.create(tenant=tenant, **PLUGIN)
    paused = WorkspaceExtension.objects.create(tenant=tenant, is_active=False, **SKILL)
    remote = WorkspaceExtension.objects.create(tenant=tenant, kind="mcp", title="Remote")
    for name in [
        foreign.name,
        paused.name,
        plugin.name,
        remote.name,
        "custom_" + remote.pk.hex,
    ]:
        config = {**PLUGIN, "title": "Combined", "checks": [name, "json_shape"]}
        assert client.post(URL, config, format="json").status_code == 400
        assert client.post(URL + "preview/", config, format="json").status_code == 400
        assert (
            client.patch(
                URL + str(plugin.pk) + "/", {"checks": [name]}, format="json"
            ).status_code
            == 400
        )
    assert client.post(URL + "preview/", REMOTE, format="json").status_code == 400


@pytest.mark.parametrize(
    "settings",
    [
        {"avoid_terms": ["QUEUE"]},
        {"avoid_terms": [str(i) for i in range(19)]},
        {"terms": ["multi\nline"]},
        {"match_mode": "regex"},
        {"kind": "plugin", "terms": [], "checks": ["json_shape"], "case_sensitive": True},
    ],
)
def test_invalid_skill_settings(client, settings):
    assert client.post(URL, {**SKILL, **settings}, format="json").status_code == 400


@pytest.mark.parametrize(
    "config",
    [
        {**SKILL, "terms": ["A", "a"]},
        {**PLUGIN, "checks": ["execute"]},
        {**PLUGIN, "checks": ["custom_deadbeef"]},
        {**PLUGIN, "token": "x"},
        {**REMOTE, "endpoint": "https://127.0.0.1/mcp"},
        {**REMOTE, "endpoint": "http://example.com/mcp"},
        {**REMOTE, "endpoint": "https://example.com/mcp?secret=x"},
    ],
)
def test_no_execution_recursive_bindings_or_private_destinations(client, config):
    assert client.post(URL, config, format="json").status_code == 400
    assert not WorkspaceExtension.objects.exists()


@pytest.fixture
def server(monkeypatch):
    state = SimpleNamespace(calls=[], readonly=True, stream=False, fail=False)
    monkeypatch.setattr(egress, "_addresses", lambda *a: ["8.8.8.8"])

    def respond(req):
        packet = json.loads(req.content)
        state.calls.append(packet)
        assert req.headers["Authorization"] == "Bearer fixture-key"
        assert req.headers["Host"] == "docs.example.com"
        assert req.url.host == "8.8.8.8"
        assert b"sensitive submission" not in req.content
        method = packet["method"]
        if method == "initialize":
            return httpx.Response(
                200,
                headers={"Mcp-Session-Id": "test-id"},
                json={"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2025-06-18"}},
            )
        assert req.headers["Mcp-Session-Id"] == "test-id"
        assert req.headers["MCP-Protocol-Version"] == "2025-06-18"
        if method == "notifications/initialized":
            return httpx.Response(202)
        if method == "tools/list":
            result = {
                "tools": [
                    {
                        "name": "reference",
                        "annotations": {"readOnlyHint": state.readonly},
                        "inputSchema": {
                            "type": "object",
                            "properties": {"chapter": {"type": "integer"}},
                        },
                    },
                    {"name": "write"},
                ]
            }
        else:
            assert method == "tools/call"
            assert packet["params"] == {"name": "reference", "arguments": {"chapter": 2}}
            result = {
                "isError": state.fail,
                "content": [{"type": "text", "text": "Chapter two fixture-key"}],
            }
        payload = {"jsonrpc": "2.0", "id": packet["id"], "result": result}
        if state.stream:
            return httpx.Response(
                200,
                headers={"Content-Type": "text/event-stream"},
                text=": ping\r\n\r\ndata: " + json.dumps(payload) + "\r\n\r\n",
            )
        return httpx.Response(200, json=payload)

    original = egress.client
    monkeypatch.setattr(
        egress,
        "client",
        lambda *a, **kw: original(*a, transport=httpx.MockTransport(respond), **kw),
    )
    return state


@pytest.mark.parametrize("stream", [True, False])
def test_mcp_binds_only_a_fixed_reference_and_rechecks_access(client, tenant, server, stream):
    server.stream = stream
    created = client.post(URL, REMOTE, format="json")
    assert created.status_code == 201, created.content
    assert "fixture-key" not in created.content.decode()
    assert "fixture-key" not in WorkspaceExtension.objects.get().encrypted_token
    obj = created.json()
    detail = URL + obj["id"] + "/"
    assert client.post(
        URL + "discover/", {"id": obj["id"], "endpoint": ENDPOINT}, format="json"
    ).json() == {"tools": [{"name": "reference", "inputs": ["chapter"]}]}
    assert client.post(detail + "test/").json() == {"text": "Chapter two [redacted]"}
    assert (
        client.patch(
            detail, {"endpoint": "https://other.example.com/mcp"}, format="json"
        ).status_code
        == 400
    )
    assert client.post(PROFILE, body(obj["name"]), format="json").json()["risk"] == "elevated"
    log = []
    tool = tool_for(tenant, REMOTE, log)
    assert "Chapter two" in tool.invoke({})
    assert log == [(obj["tool"], True)]
    server.readonly = False
    assert "no longer" in tool.invoke({})
    assert server.calls[-1]["method"] == "tools/list"
    assert log[-1][1] is False
    server.readonly = True
    server.fail = True
    assert client.post(detail + "test/").status_code == 400
    assert client.patch(detail, {"is_active": False}, format="json").status_code == 200
    assert "unavailable" in tool.invoke({})
    assert "fixture-key" not in str(list(AuditLog.objects.values_list("payload", flat=True)))


@pytest.mark.django_db(transaction=True)
def test_a_lead_agent_collects_local_and_remote_evidence_in_one_session(client, tenant, server):
    from gradellm.agents.backend import SandboxSessionBackend
    from gradellm.agents.harness import AgentHarness
    from gradellm.sandbox.base import SandboxLimits
    from gradellm.sandbox.providers import LocalSandbox
    from tests.test_agents import ScriptedChatModel, _call, _text

    definitions = [
        client.post(URL, config, format="json").json() for config in [SKILL, PLUGIN, REMOTE]
    ]
    assigned = ["read", "json_shape"] + [ext["name"] for ext in definitions]
    response = client.post(PROFILE, {**body("read"), "skills": assigned}, format="json")
    assert response.status_code == 201, response.content
    lead = from_profile(GraderProfile.objects.get(tenant=tenant))
    calls = ["inspect_json_shape"] + [ext["tool"] for ext in definitions]

    class ReviewModel(ScriptedChatModel):
        def _reply(self, role, turn):
            if turn < len(calls):
                tool = calls[turn]
                return _call(
                    tool,
                    {} if tool.startswith("mcp_") else {"path": "package.json"},
                    f"call-{turn}",
                )
            return _text("Read the package and compared it with the reference.")

    text = '{"name":"Queue","scripts":{"test":"sensitive submission contents"}}'
    asset = AssetView(
        "1", "package.json", "text", "text/plain", "", len(text), "hash", {}, {}, text=text
    )
    model = ReviewModel()
    with LocalSandbox().create(
        files={"package.json": text.encode()},
        limits=SandboxLimits(timeout_s=20, memory_mb=256, max_commands=5),
    ) as session:
        harness = AgentHarness(
            model=model,
            backend=SandboxSessionBackend(session),
            specialists=[],
            context=ToolContext(tenant_slug=tenant.slug, assets=(asset,)),
        )
        harness.lead = lead
        result = harness.investigate("Inspect the provided package.")
        assert set(calls) <= set(harness.tool_names()) == set(model.bound_tool_sets[0])
        assert "run_command" not in harness.tool_names()
        assert [r["tool"] for r in result.transcript] == calls
        assert all(r["ok"] for r in result.transcript)
        assert "Queue · 1 found" in result.transcript[1]["result"]
        assert "Package inventory" in result.transcript[2]["result"]
        assert "Chapter two" in result.transcript[3]["result"]
        assert "fixture-key" not in str(result.transcript)
