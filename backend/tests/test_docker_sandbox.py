from __future__ import annotations

import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gradellm.core.exceptions import SandboxError
from gradellm.sandbox.base import SandboxLimits, SandboxSession
from gradellm.sandbox.providers import DockerSandbox


def _completed(returncode: int = 0, stdout: bytes = b"", stderr: bytes = b""):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def test_docker_sandbox_create_passes_hardened_flags(monkeypatch):
    recorded: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        recorded.append(cmd)
        return _completed(0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    backend = DockerSandbox()
    limits = SandboxLimits(
        timeout_s=15,
        memory_mb=256,
        cpus=0.5,
        max_processes=32,
        max_file_size_mb=10,
        max_commands=5,
        network=False,
    )
    session = backend.create(files={"main.py": b"print(1)\n"}, limits=limits)
    try:
        cmd = recorded[0]
        assert "--ulimit" in cmd
        assert f"fsize={10 * 1024 * 1024}:{10 * 1024 * 1024}" in cmd
        assert "--pids-limit" in cmd and "32" in cmd
        assert "--memory" in cmd and "256m" in cmd
        assert "--read-only" in cmd
        assert "--network" in cmd and "none" in cmd
        assert "--cap-drop" in cmd and "ALL" in cmd
        assert "--security-opt" in cmd and "no-new-privileges" in cmd
    finally:
        backend.destroy(session)


def test_docker_sandbox_create_cleans_workdir_on_failure(monkeypatch, tmp_path, settings):
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_WORKDIR_ROOT": str(tmp_path)}
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: _completed(1, stderr=b"boom"))

    backend = DockerSandbox()
    with pytest.raises(SandboxError):
        backend.create(files={"a.py": b"x"}, limits=SandboxLimits())
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("cleanup_times_out", [False, True])
def test_create_timeout_removes_the_named_container_and_files(
    monkeypatch, tmp_path, settings, cleanup_times_out
):
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_WORKDIR_ROOT": str(tmp_path)}
    calls = []

    def fake_run(cmd, *, timeout, **kwargs):
        calls.append(cmd)
        if cmd[1] == "run" or cleanup_times_out:
            raise subprocess.TimeoutExpired(cmd, timeout)
        return _completed()

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(SandboxError, match="Timed out starting"):
        DockerSandbox().create(files={"src/a.py": b"example"}, limits=SandboxLimits())
    launch, cleanup = calls
    assert "--rm" in launch
    assert cleanup == ["docker", "rm", "--force", launch[launch.index("--name") + 1]]
    assert not list(tmp_path.iterdir())


def test_failed_staging_removes_partial_files_without_starting_docker(
    monkeypatch, tmp_path, settings
):
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_WORKDIR_ROOT": str(tmp_path)}
    launch = Mock()
    monkeypatch.setattr(subprocess, "run", launch)
    with pytest.raises(SandboxError, match="path escapes"):
        DockerSandbox().create(
            files={"a.py": b"example", "../b.py": b"outside"}, limits=SandboxLimits()
        )
    launch.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_docker_sandbox_exec_timeout_kills_container(monkeypatch):
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[1] == "exec":
            raise subprocess.TimeoutExpired(cmd=cmd, timeout=5)
        return _completed(0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    backend = DockerSandbox()
    session = backend.create(files={"a.py": b"x"}, limits=SandboxLimits(timeout_s=5))
    try:
        result = backend.exec(session, "sleep 60", timeout_s=5)
        assert result.timed_out is True
        assert result.exit_code == 124
        assert any(c[:3] == ["docker", "rm", "--force"] for c in calls)
    finally:
        backend.destroy(session)


def test_docker_sandbox_rejects_non_positive_timeout(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: _completed(0))
    backend = DockerSandbox()
    session = backend.create(files={"a.py": b"x"}, limits=SandboxLimits())
    try:
        with pytest.raises(SandboxError):
            backend.exec(session, "echo hi", timeout_s=0)
    finally:
        backend.destroy(session)


@pytest.mark.parametrize("policy", [None, {}])
def test_agent_limits_cannot_exceed_worker_limits_without_assignment_policy(
    monkeypatch, settings, policy
):
    from gradellm.sandbox import providers

    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "docker",
        "SANDBOX_CPU_LIMIT": "0.5",
        "SANDBOX_MEMORY_LIMIT": "384m",
        "SANDBOX_TIMEOUT_S": 30,
    }
    monkeypatch.setattr(providers, "session_for_assets", lambda assets, **kwargs: kwargs)
    ctx = SimpleNamespace(tenant_slug="demo", assets=[], sandbox=policy)
    requested = SandboxLimits(
        timeout_s=90, memory_mb=1024, cpus=1, network=True, max_commands=40
    )
    result = providers.session_for_worker(ctx, limits=requested)
    assert result["provider"] == "docker"
    assert result["tenant_slug"] == "demo"
    assert result["limits"] == SandboxLimits(
        timeout_s=30, memory_mb=384, cpus=0.5, network=False, max_commands=40
    )
    assert requested.memory_mb == 1024 and requested.network


def test_desktop_worker_opens_the_run_workspace_and_releases_it(
    monkeypatch, settings, submission, rubric
):
    from django.core.cache import cache

    from gradellm.evaluation.models import EvaluationRun
    from gradellm.sandbox import sessions

    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "docker",
        "VISUAL_SANDBOX": True,
    }
    run = EvaluationRun.objects.create(
        tenant=submission.tenant,
        submission=submission,
        rubric=rubric,
        options={"sandbox": {"max_commands": 1}},
    )
    backend = DockerSandbox()
    sandbox = SandboxSession("test", "docker", "", SandboxLimits(max_commands=1), backend)
    create = Mock(return_value=sandbox)
    destroy = Mock()
    frame = Mock(return_value="frame")
    monkeypatch.setattr(backend, "create", create)
    monkeypatch.setattr(backend, "destroy", destroy)
    monkeypatch.setattr("gradellm.sandbox.base.get_sandbox", lambda name: backend)
    monkeypatch.setattr(sessions, "frame", frame)
    key = f"screen:{run.pk}"
    slot = f"desktop-owner:{run.tenant_id}:{run.pk}"
    lease = f"desktop:{run.tenant_id}:{run.pk}"
    command = {"action": "start", "path": "src/inventory.py"}
    cache.set(lease, {"id": key}, 60)
    cache.set(slot, key, 60)
    cache.set(f"{key}:view", True, 60)
    try:
        sessions.run_desktop(str(run.pk), key, slot, command)
        create.assert_called_once()
        assert set(create.call_args.kwargs["files"]) == {"src/inventory.py", "README.md"}
        assert create.call_args.kwargs["limits"].max_commands == 1
        frame.assert_called_once_with(sandbox, command)
        destroy.assert_called_once_with(sandbox)
        assert not cache.get_many([lease, slot, key, f"{key}:view"])
    finally:
        cache.delete_many([lease, slot, key, f"{key}:view", f"{key}:claimed"])
