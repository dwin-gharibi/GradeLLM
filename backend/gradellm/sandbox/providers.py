from __future__ import annotations

import os

try:
    import resource
except ImportError:  # pragma: no cover
    resource = None  # type: ignore[assignment]
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from dataclasses import asdict

import structlog

from gradellm.core.exceptions import SandboxError
from gradellm.core.hashing import stable_hash
from gradellm.sandbox.base import (
    BaseSandbox,
    ExecResult,
    SandboxLimits,
    SandboxSession,
    is_command_allowed,
    register_sandbox,
    sandbox_registry,
)

logger = structlog.get_logger(__name__)


def _truncate(data: bytes, limit: int) -> tuple[str, bool]:
    text = data.decode("utf-8", errors="replace")
    if len(text) <= limit:
        return text, False
    half = limit // 2
    omitted = len(text) - limit
    return f"{text[:half]}\n... [{omitted} characters omitted] ...\n{text[-half:]}", True


SANDBOX_WORKDIR_ROOT_ENV = "GRADELLM_SANDBOX_WORKDIR_ROOT"

_mount_probe_results: dict[tuple[str, str, str], tuple[float, bool]] = {}


def sandbox_cache_identity() -> tuple[str, str, str]:
    from django.conf import settings

    options = settings.GRADELLM
    name = options.get("SANDBOX_PROVIDER", "none")
    provider = sandbox_registry.try_get(name)
    image = options.get("SANDBOX_IMAGE", "gradellm/sandbox:latest") if name == "docker" else ""
    if name in ("opensandbox", "kubernetes"):
        if name == "opensandbox":
            identity = {
                "origin": os.getenv("GRADELLM_OPENSANDBOX_URL"),
                "image": os.getenv("GRADELLM_OPENSANDBOX_IMAGE"),
                "has_key": bool(os.getenv("GRADELLM_OPENSANDBOX_API_KEY")),
            }
        else:
            identity = {
                key: os.getenv("GRADELLM_KUBERNETES_" + key)
                for key in ("NAMESPACE", "IMAGE", "RUNTIME_CLASS", "ISOLATION_VERIFIED")
            }
        image = stable_hash(identity)
    fingerprint = stable_hash({"image": image, "limits": asdict(_limits_from_settings())})
    return name, getattr(provider, "version", ""), fingerprint


def _sandbox_workdir_root() -> str | None:
    from django.conf import settings

    root = str(settings.GRADELLM.get("SANDBOX_WORKDIR_ROOT", "") or "").strip()
    if not root:
        return None
    os.makedirs(root, exist_ok=True)
    return root


def _relax_for_the_sandbox_user(root: str) -> None:
    os.chmod(root, 0o775)
    for base, directories, names in os.walk(root):
        for name in directories:
            os.chmod(os.path.join(base, name), 0o755)
        for name in names:
            os.chmod(os.path.join(base, name), 0o644)


def _daemon_can_see_our_files(image: str, root: str | None) -> bool:
    try:
        probe = tempfile.mkdtemp(prefix="gradellm-mountprobe-", dir=root)
    except OSError:
        return False

    marker = uuid.uuid4().hex
    try:
        with open(os.path.join(probe, "marker"), "w", encoding="utf-8") as handle:
            handle.write(marker)
        _relax_for_the_sandbox_user(probe)
        completed = subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--volume",
                f"{probe}:/probe:ro",
                image,
                "cat",
                "/probe/marker",
            ],
            capture_output=True,
            timeout=180,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        shutil.rmtree(probe, ignore_errors=True)

    return (
        completed.returncode == 0
        and completed.stdout.decode("utf-8", errors="replace").strip() == marker
    )


def _safe_join(root: str, path: str) -> str:
    candidate = os.path.realpath(os.path.join(root, path.lstrip("/")))
    root_real = os.path.realpath(root)
    if candidate != root_real and not candidate.startswith(root_real + os.sep):
        raise SandboxError(f"path escapes the sandbox: {path!r}")
    return candidate


@register_sandbox
class LocalSandbox(BaseSandbox):
    name = "local"
    version = "0.2.0"
    is_isolated = False
    priority = 10

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession:
        workdir = tempfile.mkdtemp(prefix="gradellm-sbx-")
        for path, data in files.items():
            target = _safe_join(workdir, path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(data)

        session = SandboxSession(
            id=f"local-{uuid.uuid4().hex[:12]}",
            provider=self.name,
            workdir=workdir,
            limits=limits,
        )
        session._backend = self
        logger.info("sandbox.created", provider=self.name, id=session.id, files=len(files))
        return session

    def exec(self, session, command: str, *, timeout_s: int | None = None) -> ExecResult:
        allowed, reason = is_command_allowed(command, session.limits)
        if not allowed:
            return ExecResult(command=command, exit_code=126, stderr=reason)

        timeout = session.limits.timeout_s if timeout_s is None else timeout_s
        if timeout <= 0:
            raise SandboxError("timeout_s must be positive")
        started = time.perf_counter()
        proc: subprocess.Popen[bytes] | None = None
        try:
            proc = subprocess.Popen(
                ["/bin/sh", "-c", command],
                cwd=session.workdir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                preexec_fn=_rlimit_setter(session.limits) if os.name == "posix" else None,
                env=_sandbox_env(session.workdir, session.limits),
            )
            raw_out, raw_err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            if proc is not None:
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    proc.kill()
                raw_out, _ = proc.communicate()
            else:
                raw_out = b""
            stdout, _ = _truncate(raw_out or b"", session.limits.max_output_bytes)
            return ExecResult(
                command=command,
                exit_code=124,
                stdout=stdout,
                stderr=f"Timed out after {timeout}s.",
                duration_ms=int(timeout * 1000),
                timed_out=True,
            )
        except OSError as exc:
            return ExecResult(command=command, exit_code=127, stderr=str(exc))

        stdout, cut_out = _truncate(raw_out, session.limits.max_output_bytes)
        stderr, cut_err = _truncate(raw_err, session.limits.max_output_bytes)
        return ExecResult(
            command=command,
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            duration_ms=int((time.perf_counter() - started) * 1000),
            truncated=cut_out or cut_err,
        )

    def read_file(self, session, path: str, *, max_bytes: int = 200_000) -> str:
        target = _safe_join(session.workdir, path)
        if not os.path.isfile(target):
            raise SandboxError(f"no such file: {path}")
        with open(target, "rb") as handle:
            text, _ = _truncate(handle.read(max_bytes + 1), max_bytes)
        return text

    def write_file(self, session, path: str, content: str) -> None:
        target = _safe_join(session.workdir, path)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)

    def list_dir(self, session, path: str = ".") -> list[str]:
        target = _safe_join(session.workdir, path)
        if not os.path.isdir(target):
            raise SandboxError(f"not a directory: {path}")
        entries = []
        for name in sorted(os.listdir(target)):
            full = os.path.join(target, name)
            entries.append(f"{name}/" if os.path.isdir(full) else name)
        return entries

    def destroy(self, session) -> None:
        shutil.rmtree(session.workdir, ignore_errors=True)
        logger.info("sandbox.destroyed", provider=self.name, id=session.id)


def _rlimit_setter(limits: SandboxLimits):
    def apply() -> None:  # pragma: no cover
        if resource is not None:
            memory_bytes = limits.memory_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
            resource.setrlimit(
                resource.RLIMIT_NPROC, (limits.max_processes, limits.max_processes)
            )
            file_bytes = limits.max_file_size_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))
            cpu_seconds = max(1, int(limits.timeout_s * max(1.0, limits.cpus)))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if hasattr(os, "setsid"):
            os.setsid()

    return apply


def _sandbox_env(workdir: str, limits: SandboxLimits) -> dict:
    env = {
        "PATH": os.pathsep.join(
            (os.path.dirname(sys.executable), "/usr/local/bin:/usr/bin:/bin")
        ),
        "HOME": workdir,
        "TMPDIR": workdir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "NO_COLOR": "1",
        "CI": "1",
    }
    if not limits.network:
        env.update({"http_proxy": "http://127.0.0.1:1", "https_proxy": "http://127.0.0.1:1"})
    return env


@register_sandbox
class DockerSandbox(BaseSandbox):
    name = "docker"
    version = "0.2.0"
    is_isolated = True
    priority = 80

    def is_available(self) -> bool:
        cached = self.last_availability()
        if cached is not None:
            return cached
        return self._daemon_shares_our_filesystem()

    def _probe_key(self):
        return (
            self._image(),
            _sandbox_workdir_root() or tempfile.gettempdir(),
            os.getenv("DOCKER_HOST", ""),
        )

    def last_availability(self) -> bool | None:
        if not shutil.which("docker"):
            return False
        cached = _mount_probe_results.get(self._probe_key())
        if cached and time.monotonic() < cached[0]:
            return cached[1]
        return None

    def _daemon_responds(self) -> bool:
        try:
            completed = subprocess.run(
                ["docker", "info"], capture_output=True, timeout=15, check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return completed.returncode == 0

    def _daemon_shares_our_filesystem(self) -> bool:
        key = self._probe_key()
        available = self._daemon_responds() and _daemon_can_see_our_files(key[0], key[1])
        _mount_probe_results[key] = (time.monotonic() + (60 if available else 5), available)
        return available

    def unavailable_reason(self) -> str:
        if not shutil.which("docker"):
            return "the docker binary is not on PATH"
        if not self._daemon_responds():
            return "the docker daemon is not reachable"
        root = _sandbox_workdir_root() or tempfile.gettempdir()
        return (
            f"the docker daemon cannot read {root}. A sandbox gets its files "
            "through a bind mount, so that path has to mean the same thing to "
            "this process and to the daemon - which it does not when the "
            "worker is itself a container talking to the host's daemon. Bind "
            "one directory into the worker at its own host path and point "
            f"{SANDBOX_WORKDIR_ROOT_ENV} at it, and make sure the daemon can "
            f"pull or already has {self._image()}."
        )

    def _image(self) -> str:
        from django.conf import settings

        return settings.GRADELLM.get("SANDBOX_IMAGE", "gradellm/sandbox:latest")

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession:
        with ExitStack() as cleanup:
            host_dir = tempfile.mkdtemp(prefix="gradellm-sbx-", dir=_sandbox_workdir_root())
            cleanup.callback(shutil.rmtree, host_dir, ignore_errors=True)
            for path, data in files.items():
                target = _safe_join(host_dir, path)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as handle:
                    handle.write(data)
            _relax_for_the_sandbox_user(host_dir)

            session = SandboxSession(
                id=f"gradellm-{uuid.uuid4().hex}",
                provider=self.name,
                workdir=host_dir,
                limits=limits,
                _backend=self,
            )
            cleanup.callback(self._remove_container, session.id)
            self._start_container(session)
            logger.info("sandbox.created", provider=self.name, id=session.id, files=len(files))
            cleanup.pop_all()
            return session

    def _start_container(self, session: SandboxSession) -> None:
        limits = session.limits
        command = [
            "docker",
            "run",
            "--detach",
            "--rm",
            "--name",
            session.id,
            "--workdir",
            "/workspace",
            "--volume",
            f"{session.workdir}:/workspace",
            "--memory",
            f"{limits.memory_mb}m",
            "--memory-swap",
            f"{limits.memory_mb}m",
            "--cpus",
            str(limits.cpus),
            "--pids-limit",
            str(limits.max_processes),
            "--ulimit",
            f"fsize={limits.max_file_size_mb * 1024 * 1024}:{limits.max_file_size_mb * 1024 * 1024}",
            "--network",
            "bridge" if limits.network else "none",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=256m",
            "--user",
            "65534:65534",
            self._image(),
            "sleep",
            str(max(limits.timeout_s * limits.max_commands, 600)),
        ]
        try:
            completed = subprocess.run(command, capture_output=True, timeout=120, check=False)
        except subprocess.TimeoutExpired:
            raise SandboxError("Timed out starting the sandbox container.") from None
        except OSError:
            raise SandboxError("Could not launch Docker for the sandbox.") from None
        if completed.returncode != 0:
            raise SandboxError(
                f"could not start the sandbox container: "
                f"{completed.stderr.decode('utf-8', errors='replace')[:500]}"
            )

    def _remove_container(self, container_id: str) -> None:
        try:
            removed = subprocess.run(
                ["docker", "rm", "--force", container_id],
                capture_output=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            logger.warning("sandbox.cleanup_unconfirmed", provider=self.name, id=container_id)
            return
        if removed.returncode == 0:
            logger.info("sandbox.destroyed", provider=self.name, id=container_id)
        elif b"No such container" not in (removed.stderr or b""):
            logger.warning("sandbox.cleanup_unconfirmed", provider=self.name, id=container_id)

    def exec(self, session, command: str, *, timeout_s: int | None = None) -> ExecResult:
        allowed, reason = is_command_allowed(command, session.limits)
        if not allowed:
            return ExecResult(command=command, exit_code=126, stderr=reason)

        timeout = session.limits.timeout_s if timeout_s is None else timeout_s
        if timeout <= 0:
            raise SandboxError("timeout_s must be positive")
        started = time.perf_counter()
        try:
            completed = subprocess.run(
                [
                    "docker",
                    "exec",
                    "--workdir",
                    "/workspace",
                    session.id,
                    "timeout",
                    "--kill-after=2s",
                    f"{timeout}s",
                    "/bin/sh",
                    "-c",
                    f"timeout -k 5 {int(timeout)} /bin/sh -c {shlex.quote(command)}",
                ],
                capture_output=True,
                timeout=timeout + 10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            self._remove_container(session.id)
            return ExecResult(
                command=command,
                exit_code=124,
                stderr=f"Timed out after {timeout}s.",
                duration_ms=int(timeout * 1000),
                timed_out=True,
            )

        stdout, cut_out = _truncate(completed.stdout, session.limits.max_output_bytes)
        stderr, cut_err = _truncate(completed.stderr, session.limits.max_output_bytes)
        return ExecResult(
            command=command,
            exit_code=completed.returncode,
            stdout=stdout,
            stderr=stderr,
            duration_ms=int((time.perf_counter() - started) * 1000),
            timed_out=completed.returncode == 124,
            truncated=cut_out or cut_err,
        )

    def read_file(self, session, path: str, *, max_bytes: int = 200_000) -> str:
        return LocalSandbox.read_file(self, session, path, max_bytes=max_bytes)

    def write_file(self, session, path: str, content: str) -> None:
        LocalSandbox.write_file(self, session, path, content)

    def list_dir(self, session, path: str = ".") -> list[str]:
        return LocalSandbox.list_dir(self, session, path)

    def destroy(self, session) -> None:
        try:
            self._remove_container(session.id)
        finally:
            shutil.rmtree(session.workdir, ignore_errors=True)


def session_for_worker(ctx, *, limits: SandboxLimits | None = None):
    from dataclasses import replace

    from django.conf import settings

    from gradellm.sandbox.remote_targets import is_profile_driver

    workspace = getattr(ctx, "tenant_slug", "")
    policy = ctx.sandbox or {}
    deployed = settings.GRADELLM.get("SANDBOX_PROVIDER", "none")
    if is_profile_driver(deployed):
        return None
    requested = policy.get("provider", deployed)
    if requested != deployed or (policy and requested in ("", "none", "disabled")):
        return None
    ceiling = _limits_from_settings()
    limits = limits or ceiling
    effective = replace(
        limits,
        timeout_s=min(
            limits.timeout_s, ceiling.timeout_s, policy.get("timeout_s", ceiling.timeout_s)
        ),
        memory_mb=min(
            limits.memory_mb, ceiling.memory_mb, policy.get("memory_mb", ceiling.memory_mb)
        ),
        cpus=min(limits.cpus, ceiling.cpus, policy.get("cpus", ceiling.cpus)),
        max_processes=min(limits.max_processes, ceiling.max_processes),
        max_output_bytes=min(limits.max_output_bytes, ceiling.max_output_bytes),
        max_file_size_mb=min(limits.max_file_size_mb, ceiling.max_file_size_mb),
        max_commands=min(
            limits.max_commands,
            ceiling.max_commands,
            policy.get("max_commands", ceiling.max_commands),
        ),
        network=limits.network and ceiling.network and policy.get("network", ceiling.network),
    )
    return session_for_assets(
        ctx.assets, limits=effective, provider=deployed, tenant_slug=workspace
    )


def session_for_assets(
    assets, *, limits: SandboxLimits | None = None, provider: str = "", tenant_slug: str = ""
):
    from django.conf import settings

    from gradellm.sandbox.base import get_sandbox
    from gradellm.sandbox.remote_targets import allows_workspace, is_profile_driver
    from gradellm.submissions.models import Asset
    from gradellm.submissions.storage import read_asset_bytes, valid_asset_path

    if not tenant_slug:
        return None
    backend = get_sandbox(provider)
    if (
        backend is None
        or (is_profile_driver(backend.name) and not provider)
        or not allows_workspace(backend.name, tenant_slug)
    ):
        return None

    views = {}
    for view in assets:
        try:
            identifier = uuid.UUID(str(view.id))
        except (AttributeError, ValueError):
            raise SandboxError("An asset is unavailable in this workspace.") from None
        if (
            identifier in views
            or len(views) >= settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"]
            or not valid_asset_path(view.path)
            or getattr(view, "tenant_slug", "") not in {"", tenant_slug}
        ):
            raise SandboxError("An asset is unavailable in this workspace.")
        views[identifier] = view
    if not views:
        return None

    inventory = (
        Asset.objects.filter(
            pk__in=views.keys(),
            tenant__slug=tenant_slug,
            submission__tenant__slug=tenant_slug,
            submission__assignment__tenant__slug=tenant_slug,
        )
        .select_related("tenant")
        .only(
            "tenant__slug",
            "submission_id",
            "path",
            "storage_key",
            "size_bytes",
            "content_hash",
            "metadata",
            "text_content",
        )
        .order_by()
    )
    files: dict[str, bytes] = {}
    submission_id = None
    remaining = settings.GRADELLM["MAX_EXPANDED_BYTES"]
    for asset in inventory.iterator(chunk_size=64):
        view = views.pop(asset.pk)
        if (
            asset.path != view.path
            or asset.content_hash != getattr(view, "content_hash", asset.content_hash)
            or asset.size_bytes != getattr(view, "size_bytes", asset.size_bytes)
            or asset.storage_key != getattr(view, "storage_key", asset.storage_key)
            or (submission_id is not None and submission_id != asset.submission_id)
        ):
            raise SandboxError("An asset is unavailable in this workspace.")
        submission_id = asset.submission_id
        if asset.metadata.get("archive") and asset.path.lower().endswith(".zip"):
            continue
        if asset.path in files:
            raise SandboxError("The submission contains conflicting file paths.")
        remaining -= asset.size_bytes
        if remaining < 0:
            raise SandboxError("The submission exceeds the workspace size limit.")
        try:
            files[asset.path] = read_asset_bytes(asset)
        except Exception:
            logger.warning("sandbox.asset_unreadable", asset_id=str(asset.pk))
            raise SandboxError(
                "A submitted file could not be read or verified. The sandbox was not started."
            ) from None

    if views:
        raise SandboxError("An asset is unavailable in this workspace.")
    if not files:
        return None
    for path in files:
        parent = path.rpartition("/")[0]
        while parent:
            if parent in files:
                raise SandboxError("The submission contains conflicting file paths.")
            parent = parent.rpartition("/")[0]
    return backend.create(files=files, limits=limits or _limits_from_settings())


def _limits_from_settings() -> SandboxLimits:
    from django.conf import settings

    config = settings.GRADELLM
    return SandboxLimits(
        timeout_s=int(config.get("SANDBOX_TIMEOUT_S", 120)),
        memory_mb=_parse_memory(config.get("SANDBOX_MEMORY_LIMIT", "1g")),
        cpus=float(config.get("SANDBOX_CPU_LIMIT", 1)),
    )


def _parse_memory(value: str | int) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip().lower()
    if text.endswith("g"):
        return int(float(text[:-1]) * 1024)
    if text.endswith("m"):
        return int(float(text[:-1]))
    try:
        return int(float(text))
    except ValueError:
        return 1024
