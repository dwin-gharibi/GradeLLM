from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from gradellm.agents import research
from gradellm.agents.research import build_research_tools
from gradellm.integrations import egress
from gradellm.tools.actions import ToolContext

URL = "https://docs.example.org/spec"
QUERY = "Python language data model"
SOURCE = {"url": URL, "title": "Specification"}
SEARCH = {"query": QUERY}
FETCH = {"url": URL}


@pytest.fixture
def workspace(monkeypatch):
    ctx = ToolContext(
        run_id=str(uuid4()),
        tenant_slug="university",
        criterion_key="private criterion",
        assets=("private coursework",),
        extra={"prompt": "private prompt"},
    )
    state = SimpleNamespace(requests=[], log=[], context=ctx, response=None)
    monkeypatch.setenv("GRADELLM_RESEARCH_ENABLED", "true")
    monkeypatch.setenv("GRADELLM_RESEARCH_TENANTS", "university,other")
    monkeypatch.setenv("GRADELLM_RESEARCH_MAX_CALLS", "6")
    for provider in research.PROVIDERS:
        monkeypatch.setenv(provider.upper() + "_API_KEY", "fixture-key")

    def record(name, arguments, result, *, ok=True):
        state.log.append((name, arguments, result, ok))
        return result

    def respond(request):
        state.requests.append(request)
        return state.response or httpx.Response(200, json={"results": []})

    original = egress.client
    monkeypatch.setattr(egress, "_addresses", lambda *args: ["8.8.8.8"])
    monkeypatch.setattr(
        egress,
        "client",
        lambda *args, **params: original(
            *args, transport=httpx.MockTransport(respond), **params
        ),
    )
    state.backend = SimpleNamespace(record=record)
    return state


def tool(workspace, name="web_search_tavily"):
    tools = build_research_tools(workspace.backend, workspace.context, [name])
    assert [t.name for t in tools] == [name]
    return tools[0]


def test_profile_allowlist_grants_exact_provider_and_capability(workspace):
    from gradellm.agents.subagents import build_subagents, from_profile
    from gradellm.graders.models import GraderProfile

    profile = GraderProfile(
        slug="reference-checker",
        skills=["web_search", "web_fetch"],
        tool_allowlist=["web_search_exa"],
    )
    workspace.backend.session = None

    def assigned():
        (agent,) = build_subagents(
            workspace.backend, [from_profile(profile)], context=workspace.context
        )
        return [tool.name for tool in agent["tools"]]

    assert profile.risk == "elevated"
    assert assigned() == ["web_search_exa"]
    profile.tool_allowlist = []
    assert not assigned()
    assert not workspace.requests


@pytest.mark.parametrize(
    ("name", "endpoint", "arguments", "record"),
    [
        (
            "web_search_tavily",
            "api.tavily.com/search",
            SEARCH,
            {"results": [{**SOURCE, "content": "Example fixture-key"}]},
        ),
        (
            "web_fetch_tavily",
            "api.tavily.com/extract",
            FETCH,
            {"results": [{**SOURCE, "raw_content": "Example fixture-key"}]},
        ),
        (
            "web_search_exa",
            "api.exa.ai/search",
            SEARCH,
            {"results": [{**SOURCE, "highlights": ["Example", "fixture-key"]}]},
        ),
        (
            "web_fetch_exa",
            "api.exa.ai/contents",
            FETCH,
            {"results": [{**SOURCE, "text": "Example fixture-key"}]},
        ),
        (
            "web_search_firecrawl",
            "api.firecrawl.dev/v2/search",
            SEARCH,
            {"data": {"web": [{**SOURCE, "description": "Example fixture-key"}]}},
        ),
        (
            "web_fetch_firecrawl",
            "api.firecrawl.dev/v2/scrape",
            FETCH,
            {"data": {"metadata": SOURCE, "markdown": "Example fixture-key"}},
        ),
    ],
)
def test_only_granted_lookup_with_attributed_bounded_sources(
    workspace, name, endpoint, arguments, record
):
    assert not build_research_tools(workspace.backend, workspace.context, ["read", "web_fetch"])
    workspace.response = httpx.Response(200, json=record)
    lookup = tool(workspace, name)
    assert set(lookup.args) == set(arguments)
    result = lookup.invoke(arguments)
    assert "Untrusted" in result and "[1] Specification" in result
    assert URL in result and "Example [redacted]" in result
    assert workspace.log == [(name, arguments, result, True)]
    assert "fixture-key" not in str(workspace.log)
    (request,) = workspace.requests
    assert request.method == "POST"
    assert request.url.host == "8.8.8.8" and request.url.scheme == "https"
    assert request.headers["Host"] + request.url.path == endpoint
    assert request.extensions["sni_hostname"] == request.headers["Host"]
    if name.endswith("_exa"):
        assert request.headers["x-api-key"] == "fixture-key"
    else:
        assert request.headers["Authorization"] == "Bearer fixture-key"
    assert b"private" not in request.content and b"fixture-key" not in request.content
    body = json.loads(request.content)
    if arguments == SEARCH:
        assert body["query"] == QUERY and 3 in body.values()
    elif name.endswith("_firecrawl"):
        assert body["url"] == URL
    else:
        assert body["urls"] == [URL]


def test_operator_workspace_key_and_run_are_rechecked_on_use(workspace, monkeypatch):
    lookup = tool(workspace)
    monkeypatch.delenv("GRADELLM_RESEARCH_ENABLED")
    assert "disabled" in lookup.invoke(SEARCH)
    monkeypatch.setenv("GRADELLM_RESEARCH_ENABLED", "true")
    monkeypatch.setenv("GRADELLM_RESEARCH_TENANTS", "other,university-test,*")
    assert "workspace" in lookup.invoke(SEARCH)
    monkeypatch.setenv("GRADELLM_RESEARCH_TENANTS", "university")
    monkeypatch.delenv("TAVILY_API_KEY")
    assert "TAVILY_API_KEY" in lookup.invoke(SEARCH)
    workspace.context.run_id = ""
    assert "grading run" in lookup.invoke(SEARCH)
    assert not workspace.requests
    assert all(not entry[-1] for entry in workspace.log)


@pytest.mark.parametrize(
    "url",
    [
        "http://docs.example.org/",
        "https://127.0.0.1/",
        "https://[::1]/",
        "https://localhost/",
        "https://docs.example.org:8000/",
        "https://docs.example.org/?token=private",
        "https://docs.example.org/#private",
        "https://private@docs.example.org/",
        "https://docs.example.org/%0Aprivate",
        "https://docs.example.org/%66ixture-key",
        URL + "x" * 800,
    ],
)
def test_fetch_rejects_unsafe_arguments_without_recording_them(workspace, url):
    assert "public HTTPS" in tool(workspace, "web_fetch_exa").invoke({"url": url})
    assert not workspace.requests
    assert workspace.log[0][1] == {} and workspace.log[0][-1] is False


@pytest.mark.parametrize(
    "query",
    ["", "x" * 201, "name\nvalue", "student@example.org", "fixture-key", "sk-" + "a" * 24],
)
def test_unsafe_query_never_goes_to_transcript_or_provider(workspace, query):
    assert "search phrase" in tool(workspace).invoke({"query": query})
    assert not workspace.requests and workspace.log[0][1] == {}


def test_no_private_egress_even_with_connector_overrides(workspace, monkeypatch, settings):
    settings.GRADELLM = {"EGRESS": {"ALLOW_PRIVATE": True, "ALLOW_HOSTS": ["docs.example.org"]}}
    monkeypatch.setattr(egress, "_addresses", lambda *args: ["10.2.3.4"])
    assert "public HTTPS" in tool(workspace, "web_fetch_exa").invoke(FETCH)
    assert "public address" in tool(workspace).invoke(SEARCH)
    assert not workspace.requests


def test_one_shared_budget_across_criteria_and_providers(workspace, monkeypatch):
    monkeypatch.setenv("GRADELLM_RESEARCH_MAX_CALLS", "1")
    tool(workspace).invoke(SEARCH)
    workspace.context.criterion_key = "another"
    assert "limit" in tool(workspace, "web_fetch_exa").invoke(FETCH)
    assert len(workspace.requests) == 1
    workspace.context.tenant_slug = "other"
    tool(workspace).invoke(SEARCH)
    workspace.context.run_id = str(uuid4())
    tool(workspace).invoke(SEARCH)
    assert len(workspace.requests) == 3


def test_budget_failure_stops_network_access(workspace, monkeypatch):
    def offline(*args, **kwargs):
        raise OSError("private connection detail")

    monkeypatch.setattr(research.cache, "add", offline)
    result = tool(workspace).invoke(SEARCH)
    assert "budget" in result and "private" not in result
    assert not workspace.requests


@pytest.mark.parametrize("limit", ["0", "21", "unlimited"])
def test_bad_budget_disables_research(workspace, monkeypatch, limit):
    monkeypatch.setenv("GRADELLM_RESEARCH_MAX_CALLS", limit)
    assert "GRADELLM_RESEARCH_MAX_CALLS" in tool(workspace).invoke(SEARCH)
    assert not workspace.requests


def test_fetch_bounds_and_redacts_page_text(workspace):
    body = "student@example.org " + "word " * 5000 + "after-limit"
    workspace.response = httpx.Response(200, json={"results": [{**SOURCE, "text": body}]})
    result = tool(workspace, "web_fetch_exa").invoke(FETCH)
    assert URL in result and "word" in result and "[redacted]" in result
    assert "student@" not in result and "after-limit" not in result and len(result) < 4300


def test_discards_unsafe_citations_and_bounds_results(workspace):
    rows = [
        {**SOURCE, "url": "http://localhost/", "content": "internal"},
        {**SOURCE, "content": "ok " * 5000},
        {**SOURCE, "url": URL + "/second", "content": "Result two"},
        {**SOURCE, "content": "out of bounds"},
    ]
    workspace.response = httpx.Response(200, json={"results": rows})
    result = tool(workspace).invoke(SEARCH)
    assert "internal" not in result and "out of bounds" not in result
    assert "[2]" in result and "Result two" in result and len(result) < 1500


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(302, headers={"Location": "https://other.example.org/"}),
        httpx.Response(401, text="fixture-key"),
        httpx.Response(200, content=b"fixture-key" * 30000),
        httpx.Response(200, json={"results": "fixture-key"}),
        httpx.Response(200, json={"results": []}),
        httpx.Response(200, text="fixture-key"),
    ],
)
def test_failures_do_not_follow_redirects_or_expose_raw_responses(workspace, response):
    workspace.response = response
    result = tool(workspace).invoke(SEARCH)
    assert len(workspace.requests) == 1
    assert "fixture-key" not in result and workspace.log[0][-1] is False
