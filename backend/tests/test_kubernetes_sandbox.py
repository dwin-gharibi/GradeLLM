from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from gradellm.core.exceptions import SandboxError
from gradellm.sandbox import kubernetes as kube
from gradellm.sandbox.base import SandboxLimits, get_sandbox, sandbox_registry

IMAGE = "registry.example.edu/grade@sha256:" + "a" * 64
NAMESPACE = "gradellm-sandboxes"
PODS = f"/api/v1/namespaces/{NAMESPACE}/pods"


@pytest.fixture
def server(monkeypatch):
    for option, value in {
        "NAMESPACE": NAMESPACE,
        "IMAGE": IMAGE,
        "ISOLATION_VERIFIED": "1",
        "RUNTIME_CLASS": "gvisor",
    }.items():
        monkeypatch.setenv("GRADELLM_KUBERNETES_" + option, value)
    monkeypatch.delenv("KUBECONFIG", raising=False)
    monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "cluster.example")
    monkeypatch.setenv("KUBERNETES_SERVICE_PORT", "443")
    monkeypatch.setattr(kube.shutil, "which", lambda name: "/opt/bin/kubectl")
    monkeypatch.setattr(kube.time, "sleep", lambda _: None)
    state = SimpleNamespace(
        calls=[],
        pod=None,
        deleted=[],
        commands=[],
        uploads=[],
        probe=b"ready",
        policies=[{"spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}}],
        output=b"[0,false,false,3,0]\nok\n",
        admission=None,
        lose_create=False,
    )

    def api(config, args, *, stdin, timeout, maximum):
        body = stdin.read()
        assert config.namespace == NAMESPACE
        assert 0 < timeout <= 125 and 0 < maximum < 4 * 1024 * 1024
        assert config.binary == "/opt/bin/kubectl"
        state.calls.append(args)
        if args[0] == "create":
            assert args == ["create", "--raw", PODS, "-f", "-"]
            state.pod = json.loads(body)
            state.pod["metadata"]["uid"] = "pod-uid"
            state.pod["status"] = {"phase": "Pending"}
            if state.admission:
                state.admission(state.pod["spec"])
            if state.lose_create:
                raise TimeoutError
            return json.dumps(state.pod).encode()
        if args[0] == "get" and args[2].endswith("/networkpolicies"):
            assert (
                args[2] == f"/apis/networking.k8s.io/v1/namespaces/{NAMESPACE}/networkpolicies"
            )
            return json.dumps({"items": state.policies}).encode()
        name = state.pod["metadata"]["name"]
        url = PODS + "/" + name
        if args == ["get", "--raw", url]:
            state.pod["status"] = {
                "phase": "Running",
                "conditions": [{"type": "Ready", "status": "True"}],
            }
            return json.dumps(state.pod).encode()
        if args == ["delete", "--raw", url, "-f", "-"]:
            state.deleted.append(json.loads(body))
            return b"{}"
        assert args[:-1] == [
            "exec",
            "-i",
            "-q",
            name,
            "-c",
            "runner",
            "--",
            "python3",
            "-I",
            "-S",
            "-c",
        ]
        if args[-1] == kube._PROBE:
            assert not body
            return state.probe
        if args[-1] == kube._UPLOAD:
            header, data = body.split(b"\n", 1)
            files = {}
            for path, size in json.loads(header):
                files[path] = data[:size]
                data = data[size:]
            assert not data
            state.uploads.append(files)
            return b"uploaded"
        assert args[-1] == kube._EXEC
        state.commands.append(json.loads(body))
        if isinstance(state.output, Exception):
            raise state.output
        return state.output

    monkeypatch.setattr(kube, "_kubectl", api)
    return state


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("NAMESPACE", "default"),
        ("NAMESPACE", "kube-system"),
        ("NAMESPACE", "../other"),
        ("IMAGE", "registry.example.edu/grade:latest"),
        ("RUNTIME_CLASS", ""),
        ("ISOLATION_VERIFIED", "0"),
    ],
)
def test_requires_explicit_worker_isolation_before_any_request(
    server, monkeypatch, field, value
):
    monkeypatch.setenv("GRADELLM_KUBERNETES_" + field, value)
    assert get_sandbox("kubernetes") is None
    with pytest.raises(SandboxError):
        sandbox_registry.get("kubernetes").create(files={}, limits=SandboxLimits())
    assert not server.calls


def test_offline_pod_binary_stdin_limits_and_cleanup(server):
    provider = get_sandbox("kubernetes")
    assert provider.is_isolated
    path = "src/a $(literal).py"
    files = {path: b"binary\x00data"}
    limits = SandboxLimits(
        memory_mb=256, cpus=0.5, timeout_s=15, max_commands=2, max_output_bytes=16
    )
    with provider.create(files=files, limits=limits) as session:
        root = Path(session.workdir)
        pod = server.pod["spec"]
        assert pod["runtimeClassName"] == "gvisor"
        assert pod["serviceAccountName"] == "gradellm-sandbox"
        assert not pod["automountServiceAccountToken"] and not pod["enableServiceLinks"]
        assert pod["securityContext"]["runAsNonRoot"]
        assert pod["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
        assert pod["restartPolicy"] == "Never" and pod["activeDeadlineSeconds"] == 120
        assert all("emptyDir" in volume for volume in pod["volumes"])
        (runner,) = pod["containers"]
        assert runner["image"] == IMAGE
        assert runner["resources"]["limits"] == {
            "cpu": "500m",
            "memory": "256Mi",
            "ephemeral-storage": "768Mi",
        }
        assert runner["securityContext"] == {
            "readOnlyRootFilesystem": True,
            "allowPrivilegeEscalation": False,
            "capabilities": {"drop": ["ALL"]},
        }
        assert server.uploads == [files]
        assert session.read_file(path, max_bytes=6) == "binary"
        assert session.list_dir() == ["src/"]
        session.write_file("probe.py", "probe")
        (root / "probe.py").write_text("updated", encoding="utf-8")
        assert session.exec("curl https://example.com").exit_code == 126
        server.output = b"[7,false,false,2,3]\nokerr"
        result = session.exec("run-student-test", timeout_s=4)
        assert result.exit_code == 7 and result.stdout == "ok" and result.stderr == "err"
        assert server.uploads[1:] == [{"probe.py": b"probe"}, {"probe.py": b"updated"}]
        assert server.commands == [["run-student-test", 4, 16, 256, 128 * 1024 * 1024]]
        assert all(
            "run-student-test" not in str(args) and path not in str(args)
            for args in server.calls
        )
        assert session.exec("no budget").exit_code == 124
    assert not root.exists()
    assert len(server.deleted) == 1 and server.deleted[0]["preconditions"] == {"uid": "pod-uid"}


@pytest.mark.parametrize("issue", ["no-policy", "allow", "sidecar", "mounted", "probe", "lost"])
def test_never_uploads_to_an_unverified_pod(server, issue):
    if issue == "no-policy":
        server.policies.clear()
    elif issue == "allow":
        server.policies.append({"spec": {"egress": [{}]}})
    elif issue == "sidecar":
        server.admission = lambda spec: spec["containers"].append({"name": "extra"})
    elif issue == "mounted":
        server.admission = lambda spec: spec.update(automountServiceAccountToken=True)
    elif issue == "probe":
        server.probe = b"wrong"
    else:
        server.lose_create = True
    with pytest.raises(SandboxError):
        kube.KubernetesSandbox().create(files={"file": b"private"}, limits=SandboxLimits())
    assert not server.uploads
    assert len(server.deleted) == (0 if issue in {"no-policy", "allow"} else 1)


@pytest.mark.parametrize(
    "output",
    [TimeoutError(), b"[124,true,false,0,0]\n", b"[137,false,true,1,0]\nx", b"incomplete"],
)
def test_timeouts_truncation_and_lost_streams_reclaim_pod(server, output):
    server.output = output
    session = kube.KubernetesSandbox().create(files={}, limits=SandboxLimits())
    if output == b"incomplete":
        with pytest.raises(SandboxError):
            session.exec("test")
    else:
        result = session.exec("test")
        assert not result.ok and (result.timed_out or result.truncated)
    assert len(server.deleted) == 1 and not Path(session.workdir).exists()


def test_rejects_traversal_and_rechecks_policy_on_execution(server):
    provider = kube.KubernetesSandbox()
    for path in ("../bad", "/absolute", "a//b", "b\\c"):
        with pytest.raises(SandboxError):
            provider.create(files={path: b"input"}, limits=SandboxLimits())
    with pytest.raises(SandboxError):
        provider.create(files={}, limits=SandboxLimits(network=True))
    assert not server.calls
    with provider.create(files={}, limits=SandboxLimits()) as session:
        server.policies[0]["spec"]["ingress"] = [{}]
        with pytest.raises(SandboxError, match="allow rules"):
            session.exec("test")
    assert not server.commands and len(server.deleted) == 1
