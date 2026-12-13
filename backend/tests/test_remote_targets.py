import json

import httpx
import pytest

from gradellm.core.exceptions import SandboxError
from gradellm.core.registry import Registry
from gradellm.graders.sandbox_targets import resolve_driver
from gradellm.sandbox import remote_targets
from gradellm.sandbox.base import SandboxLimits


def _connection(name):
    return {
        "url": f"https://{name}.example.edu",
        "image": f"registry.example.edu/reviewer:{name}",
        "api_key_env": f"GRADELLM_OPENSANDBOX_KEY_{name.upper()}",
    }


@pytest.fixture
def registry(monkeypatch):
    isolated = Registry("test sandbox")
    monkeypatch.setattr(remote_targets, "sandbox_registry", isolated)
    monkeypatch.setenv("GRADELLM_SANDBOX_PROVIDER", "docker")
    monkeypatch.setenv("GRADELLM_OPENSANDBOX_API_KEY", "unrelated-deployment-key")
    for name in ("math", "code"):
        monkeypatch.setenv(_connection(name)["api_key_env"], f"test-{name}-token")
    monkeypatch.setenv(
        remote_targets.DRIVERS,
        json.dumps({name: _connection(name) for name in ("math", "code")}),
    )
    return isolated


def test_distinct_sessions_use_only_their_own_origin_credentials_and_image(
    monkeypatch, registry
):
    calls = []

    def respond(request):
        calls.append(request)
        return httpx.Response(503)

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    remote_targets.install_remote_targets()
    assert not calls
    for name in ("math", "code", "math"):
        driver = registry.get(name)
        assert driver.is_isolated and remote_targets.is_profile_driver(name)
        with pytest.raises(SandboxError):
            driver.create(files={}, limits=SandboxLimits())
        request = calls[-1]
        assert request.method == "POST"
        assert str(request.url) == _connection(name)["url"] + "/v1/sandboxes"
        assert request.headers["OPEN-SANDBOX-API-KEY"] == f"test-{name}-token"
        assert json.loads(request.content)["image"]["uri"] == _connection(name)["image"]
        assert b"token" not in request.content
        assert f"test-{name}-token" not in repr(driver)
    assert len(calls) == 3


@pytest.mark.parametrize(
    "provider", ["opensandbox", "kubernetes", "vm", "cubesandbox", "custom"]
)
def test_profile_targets_require_explicit_workspace_and_provider(
    monkeypatch, registry, provider
):
    monkeypatch.setenv(
        remote_targets.TARGETS,
        json.dumps(
            {
                "classroom": {"driver": "math", "provider": provider, "tenants": ["class-a"]},
                "labs": {"driver": "code", "provider": "vm", "tenants": ["class-b"]},
            }
        ),
    )
    remote_targets.install_remote_targets()
    assert resolve_driver(provider, "classroom", "class-a") == "math"
    assert not resolve_driver(provider, "classroom", "class-b")
    assert not resolve_driver("docker", "classroom", "class-a")
    assert remote_targets.allows_workspace("math", "class-a")
    assert not remote_targets.allows_workspace("math", "class-b")
    assert not remote_targets.allows_workspace("code", "class-a")
    assert not remote_targets.allows_workspace("code", "")
    assert remote_targets.allows_workspace("docker", "class-b")
    monkeypatch.setenv(remote_targets.TARGETS, "{}")
    assert not remote_targets.allows_workspace("math", "class-a")


@pytest.mark.parametrize(
    "bad",
    [
        {"url": "http://plain.example.edu"},
        {"url": "https://user:password@math.example.edu"},
        {"url": "https://math.example.edu/path"},
        {"api_key": "inline-secret"},
        {"api_key_env": "GRADELLM_OPENSANDBOX_API_KEY"},
        {"api_key_env": None},
        {"image": ""},
    ],
)
def test_invalid_driver_never_inherits_defaults(monkeypatch, registry, bad):
    monkeypatch.setenv(remote_targets.DRIVERS, json.dumps({"math": _connection("math") | bad}))
    remote_targets.install_remote_targets()
    assert registry.names() == []


def test_no_shadowing_or_ambiguous_secrets(monkeypatch, registry):
    sentinel = object()
    registry.register("existing", sentinel)
    for configs in (
        {"existing": _connection("math")},
        {"opensandbox": _connection("math")},
        {"local": _connection("math")},
        {"https://external.example.edu": _connection("math")},
        {"math": _connection("math"), "alias": _connection("math")},
        {"missing": _connection("absent")},
    ):
        monkeypatch.setenv(remote_targets.DRIVERS, json.dumps(configs))
        remote_targets.install_remote_targets()
        assert registry.names() == ["existing"]
        assert registry.get("existing") is sentinel


def test_profile_driver_cannot_be_selected_globally_or_read_unauthorized_files(
    monkeypatch, registry
):
    from gradellm.configuration.schemas import SandboxSection
    from gradellm.sandbox import base
    from gradellm.sandbox.providers import session_for_assets

    monkeypatch.setattr(base, "sandbox_registry", registry)
    registry.register("docker", base.BaseSandbox())
    monkeypatch.setenv(
        remote_targets.TARGETS,
        json.dumps({"lab": {"driver": "math", "provider": "vm", "tenants": ["class-a"]}}),
    )
    remote_targets.install_remote_targets()
    assert registry.get("math").is_available()
    with pytest.raises(ValueError, match="unknown sandbox provider"):
        SandboxSection(provider="math")
    assert session_for_assets([object()], provider="math", tenant_slug="class-b") is None
