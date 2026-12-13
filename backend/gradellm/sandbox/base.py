from __future__ import annotations

import shlex
import threading
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import structlog

from gradellm.core.registry import Registry

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class ExecResult:
    command: str
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    timed_out: bool = False
    peak_memory_bytes: int | None = None
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def summary(self, limit: int = 2000) -> str:
        parts = [f"$ {self.command}", f"exit={self.exit_code}"]
        if self.timed_out:
            parts.append("(timed out)")
        if self.stdout.strip():
            parts.append(f"stdout:\n{self.stdout[:limit]}")
        if self.stderr.strip():
            parts.append(f"stderr:\n{self.stderr[:limit]}")
        return "\n".join(parts)


@dataclass
class SandboxLimits:
    timeout_s: int = 120
    memory_mb: int = 1024
    cpus: float = 1.0
    max_output_bytes: int = 256 * 1024
    network: bool = False
    max_processes: int = 256
    max_file_size_mb: int = 128
    max_commands: int = 60


@dataclass
class SandboxSession:
    id: str
    provider: str
    workdir: str
    limits: SandboxLimits
    _backend: object = field(repr=False, default=None)
    _commands_run: int = field(default=0, repr=False)
    _closed: bool = field(default=False, repr=False)
    transcript: list[ExecResult] = field(default_factory=list, repr=False)

    _command_parent: SandboxSession | None = field(default=None, init=False, repr=False)
    _command_lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )

    def share_command_budget(self, parent: SandboxSession) -> None:
        self._command_parent = parent

    def _reserve_command(self) -> bool:
        with self._command_lock:
            if self._commands_run >= self.limits.max_commands:
                return False
            if self._command_parent is not None and not self._command_parent._reserve_command():
                return False
            self._commands_run += 1
            return True

    def exec(self, command: str, *, timeout_s: int | None = None) -> ExecResult:
        if self._closed:
            raise RuntimeError("this sandbox session has been closed")
        if not self._reserve_command():
            return ExecResult(
                command=command,
                exit_code=124,
                stderr=(
                    f"Command limit reached ({self.limits.max_commands}). "
                    "No further commands will run in this session."
                ),
            )
        if timeout_s is not None:
            timeout_s = min(self.limits.timeout_s, timeout_s)
        result = self._backend.exec(self, command, timeout_s=timeout_s)
        self.transcript.append(result)
        return result

    def read_file(self, path: str, *, max_bytes: int = 200_000) -> str:
        if self._closed:
            raise RuntimeError("this sandbox session has been closed")
        return self._backend.read_file(self, path, max_bytes=max_bytes)

    def write_file(self, path: str, content: str) -> None:
        if self._closed:
            raise RuntimeError("this sandbox session has been closed")
        self._backend.write_file(self, path, content)

    def list_dir(self, path: str = ".") -> list[str]:
        if self._closed:
            raise RuntimeError("this sandbox session has been closed")
        return self._backend.list_dir(self, path)

    def close(self) -> None:
        if not self._closed:
            self._backend.destroy(self)
            self._closed = True

    def __enter__(self) -> SandboxSession:
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    @property
    def commands_run(self) -> int:
        return self._commands_run


@runtime_checkable
class SandboxProvider(Protocol):
    name: str

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession: ...
    def exec(self, session, command: str, *, timeout_s: int | None) -> ExecResult: ...
    def read_file(self, session, path: str, *, max_bytes: int) -> str: ...
    def write_file(self, session, path: str, content: str) -> None: ...
    def list_dir(self, session, path: str) -> list[str]: ...
    def destroy(self, session) -> None: ...


class BaseSandbox:
    name: str = ""
    version: str = "0.1.0"
    is_isolated: bool = False
    priority: int = 0

    def is_available(self) -> bool:
        return True

    def last_availability(self) -> bool | None:
        return self.is_available()

    def unavailable_reason(self) -> str:
        return "unavailable"

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession:
        raise NotImplementedError


sandbox_registry: Registry[BaseSandbox] = Registry("sandbox provider")


def register_sandbox(cls: type[BaseSandbox]) -> type[BaseSandbox]:
    instance = cls()
    sandbox_registry.register(instance.name, instance, version=instance.version)
    return cls


def get_sandbox(name: str = "") -> BaseSandbox | None:
    from django.conf import settings

    requested = name or settings.GRADELLM.get("SANDBOX_PROVIDER", "none")
    if requested in ("", "none", "disabled"):
        return None

    provider = sandbox_registry.try_get(requested)
    if provider is None:
        logger.warning("sandbox.unknown_provider", requested=requested)
        return None
    if not provider.is_available():
        logger.warning(
            "sandbox.unavailable",
            provider=requested,
            reason=provider.unavailable_reason(),
        )
        return None
    return provider


BLOCKED_PATTERNS = (
    "rm -rf /",
    ":(){",
    "mkfs",
    "dd if=/dev/zero",
    "shutdown",
    "reboot",
    "> /dev/sda",
)


def is_command_allowed(command: str, limits: SandboxLimits) -> tuple[bool, str]:
    lowered = " ".join(command.lower().split())
    for pattern in BLOCKED_PATTERNS:
        if pattern in lowered:
            return False, f"refused: the command matches a blocked pattern ({pattern!r})"

    if not limits.network:
        for tool in ("curl", "wget", "nc ", "netcat", "ssh ", "scp "):
            if lowered.startswith(tool) or f"| {tool}" in lowered or f"&& {tool}" in lowered:
                return False, ("refused: network access is disabled for this sandbox")
    return True, ""


def quote(path: str) -> str:
    return shlex.quote(path)
