from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from gradellm.core.exceptions import SandboxError
from gradellm.sandbox.base import SandboxLimits, get_sandbox, sandbox_registry
from gradellm.sandbox.opensandbox import OpenSandbox

API = "/v1/sandboxes"
SANDBOX = API + "/sbx-a1b2"
PROXY = SANDBOX + "/proxy/44772"
TOKEN = "private-test-key"
IMAGE = "registry.example.edu/grade:nonroot"


def events(*records):
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content="".join(f"data: {json.dumps(item)}\r\n\r\n" for item in records).encode(),
    )


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("GRADELLM_OPENSANDBOX_URL", "https://isolated.example.edu/")
    monkeypatch.setenv("GRADELLM_OPENSANDBOX_API_KEY", TOKEN)
    monkeypatch.setenv("GRADELLM_OPENSANDBOX_IMAGE", IMAGE)
    state = SimpleNamespace(
        requests=[],
        failed="",
        command=None,
        root=False,
        identifier="sbx-a1b2",
        policy={
            "status": "ok",
            "mode": "deny_all",
            "enforcementMode": "dns+nft",
            "policy": {"defaultAction": "deny", "egress": []},
        },
    )

    def respond(request):
        path = request.url.path
        state.requests.append(request)
        assert request.url.host == "isolated.example.edu"
        assert request.headers["OPEN-SANDBOX-API-KEY"] == TOKEN
        assert TOKEN.encode() not in request.content
        if path == state.failed:
            return httpx.Response(
                307, headers={"Location": "https://another.example.edu"}, text=TOKEN
            )
        if path == API and request.method == "POST":
            return httpx.Response(
                202, json={"id": state.identifier, "status": {"state": "Running"}}
            )
        if path == SANDBOX and request.method == "DELETE":
            return httpx.Response(204)
        if path == SANDBOX + "/networkpolicy":
            return httpx.Response(200, json=state.policy)
        if path == PROXY + "/command":
            argv = json.loads(request.content)["argv"]
            if len(argv) == 5:
                return events(
                    {"type": "stdout", "text": "" if state.root else "gradellm-ready\n"},
                    {"type": "execution_complete", "exit_code": int(state.root)},
                )
            if isinstance(state.command, Exception):
                raise state.command
            return state.command or events(
                {"type": "stdout", "text": "remote\n"},
                {"type": "execution_complete"},
            )
        if path in {PROXY + "/ping", PROXY + "/directories", PROXY + "/files/upload"}:
            return httpx.Response(200)
        pytest.fail(f"Unexpected OpenSandbox request: {path}")

    original = httpx.Client

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return original(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    return state


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("URL", "http://control.example.edu"),
        ("URL", "https://person:password@control.example.edu"),
        ("URL", "https://control.example.edu/path"),
        ("URL", "https://control.example.edu?redirect=evil"),
        ("API_KEY", ""),
        ("IMAGE", ""),
    ],
)
def test_unconfigured_never_falls_back_to_a_host_process(server, monkeypatch, option, value):
    monkeypatch.setenv("GRADELLM_OPENSANDBOX_" + option, value)
    provider = sandbox_registry.get("opensandbox")
    assert provider.is_isolated
    assert not provider.is_available() and get_sandbox("opensandbox") is None
    with pytest.raises(SandboxError, match="GRADELLM_OPENSANDBOX"):
        provider.create(files={}, limits=SandboxLimits())
    assert not server.requests


def test_incomplete_alias_cannot_inherit_the_default_server_credentials(server):
    assert not OpenSandbox(name="independent").is_available()
    assert not OpenSandbox(
        name="independent", origin="https://other.example.edu", image=IMAGE
    ).is_available()
    provider = OpenSandbox(
        name="independent",
        origin="https://isolated.example.edu",
        image=IMAGE,
        api_key=TOKEN,
    )
    with provider.create(files={}, limits=SandboxLimits()) as session:
        assert session.provider == "independent"


def test_provisions_offline_enforces_limits_and_uploads_mirrored_probes(server):
    provider = get_sandbox("opensandbox")
    limits = SandboxLimits(
        timeout_s=12,
        memory_mb=384,
        cpus=0.75,
        max_commands=1,
        max_processes=30,
        max_file_size_mb=3,
    )
    with provider.create(files={"src/answer.py": b"binary\x00data"}, limits=limits) as session:
        root = Path(session.workdir)
        assert session.provider == "opensandbox"
        assert session.id == "sbx-a1b2"
        assert TOKEN not in repr(session)
        request = json.loads(server.requests[0].content)
        assert request["image"] == {"uri": IMAGE}
        assert request["resourceLimits"] == {"cpu": "750m", "memory": "384Mi"}
        assert request["networkPolicy"] == {"defaultAction": "deny", "egress": []}
        assert 60 <= request["timeout"] <= 3600
        assert "volumes" not in request and "env" not in request
        assert session.list_dir() == ["src/"]
        assert session.read_file("src/answer.py", max_bytes=6) == "binary"
        assert server.requests[-1].url.path == PROXY + "/files/upload"
        assert b"/workspace/src/answer.py" in server.requests[-1].content
        assert b"binary\x00data" in server.requests[-1].content
        session.write_file("new.txt", "hello")
        assert session.read_file("new.txt") == "hello"
        (root / "new.txt").write_text("edited by reviewer", encoding="utf-8")
        result = session.exec("printf remote", timeout_s=100)
        assert result.ok and result.stdout == "remote\n"
        assert b"edited by reviewer" in server.requests[-2].content
        assert b"binary\x00data" not in server.requests[-2].content
        call = json.loads(server.requests[-1].content)
        assert call["cwd"] == "/workspace" and call["timeout"] == 12000
        assert call["background"] is False
        assert call["argv"][-3:] == ["30", str(3 * 1024 * 1024), "printf remote"]
        assert session.exec("more").exit_code == 124
        assert session.commands_run == len(session.transcript) == 1
    assert server.requests[-1].method == "DELETE" and server.requests[-1].url.path == SANDBOX
    assert not root.exists()


@pytest.mark.parametrize("path", ["../file", "/absolute", "a//b", "a/../b", "$HOME/x", "a\\x"])
def test_invalid_submission_paths_are_refused_before_creation(server, path):
    with pytest.raises(SandboxError):
        OpenSandbox().create(files={path: b"secret"}, limits=SandboxLimits())
    assert not server.requests


def test_unsafe_limits_are_refused_before_creation(server):
    for limits in (
        SandboxLimits(network=True),
        SandboxLimits(memory_mb=0),
        SandboxLimits(cpus=0),
    ):
        with pytest.raises(SandboxError):
            OpenSandbox().create(files={}, limits=limits)
    assert not server.requests


@pytest.mark.parametrize("issue", ["dns", "allow", "root", "unknown", "redirect"])
def test_verifies_network_policy_and_image_before_sending_work(server, issue):
    if issue == "allow":
        server.policy["policy"]["egress"] = [{"action": "allow", "target": "example.edu"}]
    elif issue == "dns":
        server.policy["enforcementMode"] = "dns"
    elif issue == "root":
        server.root = True
    elif issue == "redirect":
        server.failed = PROXY + "/ping"
    else:
        server.policy = {}
    with pytest.raises(SandboxError) as error:
        OpenSandbox().create(files={"file": b"learner work"}, limits=SandboxLimits())
    assert TOKEN not in str(error.value)
    assert not any(b"learner work" in req.content for req in server.requests)
    assert server.requests[-1].method == "DELETE"


def test_bogus_lifecycle_id_cannot_select_another_url(server):
    server.identifier = "../../another-id"
    with pytest.raises(SandboxError):
        OpenSandbox().create(files={}, limits=SandboxLimits())
    assert len(server.requests) == 1


def test_failed_upload_closes_the_remote_session(server):
    server.failed = PROXY + "/files/upload"
    with pytest.raises(SandboxError, match="HTTP 307"):
        OpenSandbox().create(files={"file": b"learner work"}, limits=SandboxLimits())
    assert server.requests[-1].method == "DELETE"


def test_limits_output_and_preserves_nonzero_status(server):
    server.command = events(
        {"type": "init"},
        {"type": "stdout", "text": "text\n"},
        {"type": "stderr", "text": "long error"},
        {"type": "error", "error": {"ename": "CommandExecError", "exit_code": 7}},
        {"type": "execution_complete"},
    )
    with OpenSandbox().create(files={}, limits=SandboxLimits(max_output_bytes=8)) as session:
        before = len(server.requests)
        assert session.exec("curl https://example.edu").exit_code == 126
        assert len(server.requests) == before
        result = session.exec("exit 7", timeout_s=2)
        assert json.loads(server.requests[-1].content)["timeout"] == 2000
        assert result.exit_code == 7 and result.truncated
        assert result.stdout == "text\n" and result.stderr == "lon"


@pytest.mark.parametrize("transport", [True, False])
def test_timeout_reclaims_remote_and_local_resources(server, transport):
    server.command = (
        httpx.ReadTimeout(TOKEN)
        if transport
        else events({"type": "error", "error": {"ename": "CommandTimeout", "exit_code": -1}})
    )
    with OpenSandbox().create(files={}, limits=SandboxLimits()) as session:
        result = session.exec("long command")
        assert result.timed_out and result.exit_code == 124
        assert not Path(session.workdir).exists()
        assert TOKEN not in str(result)
    assert sum(r.method == "DELETE" for r in server.requests) == 1


def test_lost_stream_is_not_a_passing_run(server):
    server.command = events({"type": "stdout", "text": "ok"})
    with OpenSandbox().create(files={}, limits=SandboxLimits()) as session:
        with pytest.raises(SandboxError, match="incomplete"):
            session.exec("echo ok")
    assert server.requests[-1].method == "DELETE"


def test_excessive_output_stops_the_remote_workspace(server):
    server.command = events({"type": "stdout", "text": "x" * 90000})
    with OpenSandbox().create(files={}, limits=SandboxLimits(max_output_bytes=8)) as session:
        result = session.exec("verbose command")
        assert result.truncated and not result.ok
    assert server.requests[-1].method == "DELETE"
