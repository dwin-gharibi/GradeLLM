from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import stat
import tempfile
import threading
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import structlog

from gradellm.core.exceptions import SandboxError
from gradellm.sandbox.base import (
    BaseSandbox,
    ExecResult,
    SandboxLimits,
    SandboxSession,
    is_command_allowed,
    register_sandbox,
)

logger = structlog.get_logger(__name__)
ROOT = "/workspace"
MIB = 1024 * 1024
MAX_FILES = 2000
MAX_STAGED = 256 * MIB
MAX_OUTPUT = 2 * MIB
API = "/v1/sandboxes"

_PROBE = """
import os, resource
if os.geteuid() == 0 or os.getegid() == 0 or os.listdir('.') or not os.access('.', os.W_OK):
    raise SystemExit(1)
print('gradellm-ready')
"""
_LAUNCH = """
import os, resource, sys
if os.geteuid() == 0 or os.getegid() == 0:
    raise SystemExit(126)
for key, value in ((resource.RLIMIT_NPROC, int(sys.argv[1])),
                   (resource.RLIMIT_FSIZE, int(sys.argv[2])), (resource.RLIMIT_CORE, 0)):
    hard = resource.getrlimit(key)[1]
    size = value if hard == resource.RLIM_INFINITY else min(value, hard)
    resource.setrlimit(key, (size, size))
os.execve('/bin/sh', ['sh', '-c', sys.argv[3]],
          {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/workspace',
           'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1', 'CI': '1'})
"""


def _config(config: tuple[str | None, str | None, str | None]) -> tuple[str, str, str]:
    if config == (None, None, None):
        config = (
            os.getenv("GRADELLM_OPENSANDBOX_URL"),
            os.getenv("GRADELLM_OPENSANDBOX_API_KEY"),
            os.getenv("GRADELLM_OPENSANDBOX_IMAGE"),
        )
    url, token, image = (v.strip() if isinstance(v, str) else "" for v in config)
    url = url.rstrip("/")
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.path
            or parsed.port == 0
            or re.search(r"[\s\\?#]", url)
        ):
            raise ValueError
    except ValueError:
        raise SandboxError(
            "Set GRADELLM_OPENSANDBOX_URL to the server's HTTPS origin."
        ) from None
    if not re.fullmatch(r"[!-~]{1,2048}", token):
        raise SandboxError("Set GRADELLM_OPENSANDBOX_API_KEY on the grading worker.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,511}", image) or "://" in image:
        raise SandboxError("Set GRADELLM_OPENSANDBOX_IMAGE to a trusted non-root image.")
    return url, token, image


def _validate_limits(limits: SandboxLimits):
    if limits.network:
        raise SandboxError("The OpenSandbox provider only supports offline workloads.")
    fields = (
        limits.timeout_s,
        limits.memory_mb,
        limits.max_output_bytes,
        limits.max_commands,
        limits.max_processes,
        limits.max_file_size_mb,
    )
    if (
        any(type(value) is not int or value <= 0 for value in fields)
        or not math.isfinite(limits.cpus)
        or limits.cpus < 0.001
    ):
        raise SandboxError("OpenSandbox requires positive resource limits.")


def _relative(path: str) -> str:
    if (
        not isinstance(path, str)
        or len(path.encode()) > 1024
        or not path.isprintable()
        or "$" in path
        or "\\" in path
        or any(part in {"", ".", ".."} for part in path.split("/"))
    ):
        raise SandboxError("Invalid sandbox file path.")
    return path


def _target(session, path: str) -> Path:
    target = Path(session.workdir) / _relative(path)
    if target.resolve() != target:
        raise SandboxError("Linked files are unavailable in a sandbox mirror.")
    return target


class _ResponseLimit(SandboxError):
    pass


def _read(response: httpx.Response, maximum: int, deadline: float) -> bytearray:
    if not 200 <= response.status_code < 300:
        raise SandboxError(f"OpenSandbox returned HTTP {response.status_code}.")
    if response.headers.get("content-encoding", "identity").lower() != "identity":
        raise SandboxError("Unexpected OpenSandbox content encoding.")
    data = bytearray()
    for chunk in response.iter_bytes():
        if time.monotonic() > deadline:
            raise httpx.ReadTimeout("OpenSandbox deadline reached.")
        if len(data) + len(chunk) > maximum:
            raise _ResponseLimit("OpenSandbox exceeded the response limit.")
        data.extend(chunk)
    return data


def _execution(command: str, wire: bytearray, limit: int) -> ExecResult:
    result = ExecResult(command=command, exit_code=1)
    terminal = False
    failed = False
    output = {"stdout": bytearray(), "stderr": bytearray()}
    for line in io.BytesIO(wire):
        if not line.startswith(b"data:"):
            continue
        event = json.loads(line[5:])
        if not isinstance(event, dict):
            raise SandboxError("Invalid OpenSandbox event.")
        kind = event.get("type")
        if kind in output:
            chunk = event.get("text", "").encode("utf-8", "replace")
            result.truncated |= len(chunk) > limit
            output[kind].extend(chunk[:limit])
            limit = max(0, limit - len(chunk))
        elif kind == "error":
            failed = terminal = True
            error = event.get("error") or {}
            result.timed_out = error.get("ename") == "CommandTimeout"
            status = error.get("exit_code", error.get("evalue"))
            if result.timed_out:
                result.exit_code = 124
            elif re.fullmatch(r"-?\d{1,4}", str(status)) and int(status):
                result.exit_code = int(status)
            else:
                raise SandboxError("OpenSandbox could not start the command.")
        elif kind == "execution_complete" and not failed:
            terminal = True
            result.exit_code = int(event.get("exit_code", 0))
    if not terminal:
        raise SandboxError("OpenSandbox returned an incomplete execution stream.")
    result.stdout = output["stdout"].decode("utf-8", "ignore")
    result.stderr = output["stderr"].decode("utf-8", "ignore")
    return result


class _Session(SandboxSession):
    def __init__(self, provider, limits, origin, token):
        self.client = httpx.Client(
            base_url=origin,
            headers={"OPEN-SANDBOX-API-KEY": token, "Accept-Encoding": "identity"},
            trust_env=False,
            follow_redirects=False,
        )
        self.lock = threading.RLock()
        self.synced: dict[str, tuple[int, int, int]] = {}
        super().__init__(
            id="",
            provider=provider.name,
            _backend=provider,
            limits=limits,
            workdir=os.path.realpath(tempfile.mkdtemp(prefix="gradellm-remote-")),
        )

    @property
    def url(self):
        return f"{API}/{self.id}"

    @property
    def proxy(self):
        return self.url + "/proxy/44772"

    def request(self, method, path, *, timeout=15, **kwargs):
        deadline = time.monotonic() + timeout
        with self.client.stream(method, path, timeout=timeout, **kwargs) as response:
            if method == "DELETE" and response.status_code == 404:
                return {}
            body = _read(response, MIB, deadline)
        if not body or method == "DELETE" or path.startswith(self.proxy):
            return {}
        data = json.loads(body)
        if not isinstance(data, dict):
            raise SandboxError("Unexpected OpenSandbox response.")
        return data

    def start(self, image):
        limits = self.limits
        created = self.request(
            "POST",
            API,
            timeout=60,
            json={
                "image": {"uri": image},
                "entrypoint": ["tail", "-f", "/dev/null"],
                "timeout": max(120, min(3600, 90 + limits.timeout_s * limits.max_commands)),
                "resourceLimits": {
                    "cpu": f"{int(limits.cpus * 1000)}m",
                    "memory": f"{limits.memory_mb}Mi",
                },
                "networkPolicy": {"defaultAction": "deny", "egress": []},
            },
        )
        identifier = created.get("id")
        if not isinstance(identifier, str) or not re.fullmatch(
            r"[\w-]{1,128}", identifier, re.ASCII
        ):
            raise SandboxError("Invalid OpenSandbox session identifier.")
        self.id = identifier
        status = created
        deadline = time.monotonic() + 30
        while status.get("status", {}).get("state") in {"Pending", "Creating", "Starting"}:
            if time.monotonic() >= deadline:
                raise SandboxError("OpenSandbox did not become ready in time.")
            time.sleep(0.5)
            status = self.request("GET", self.url, timeout=5)
        if status.get("status", {}).get("state") != "Running":
            raise SandboxError("OpenSandbox failed to start.")

        for attempt in range(10):
            with self.client.stream("GET", self.proxy + "/ping", timeout=5) as response:
                if response.status_code not in {502, 503, 504} or attempt == 9:
                    _read(response, 4096, time.monotonic() + 5)
                    break
            time.sleep(0.5)
        policy = self.request("GET", self.url + "/networkpolicy")
        rules = policy.get("policy") or {}
        if (
            policy.get("status") != "ok"
            or policy.get("enforcementMode") != "dns+nft"
            or policy.get("mode") != "deny_all"
            or rules.get("defaultAction") != "deny"
            or rules.get("egress")
        ):
            raise SandboxError("OpenSandbox must enforce deny-all egress through dns+nft.")
        probe = self.run("", ["python3", "-I", "-S", "-c", _PROBE], 10)
        if not probe.ok or probe.stdout.strip() != "gradellm-ready":
            raise SandboxError(
                "OpenSandbox needs a non-root image and an empty writable /workspace."
            )

    def run(self, command, argv, timeout):
        start = time.monotonic()
        limit = min(self.limits.max_output_bytes, MAX_OUTPUT) if command else 4096
        payload = {"argv": argv, "cwd": ROOT, "timeout": timeout * 1000, "background": False}
        with self.client.stream(
            "POST",
            self.proxy + "/command",
            json=payload,
            timeout=timeout + 5,
        ) as response:
            data = _read(response, min(8 * MIB, 65536 + 12 * limit), start + timeout + 5)
        result = _execution(command, data, limit)
        result.duration_ms = int((time.monotonic() - start) * 1000)
        return result

    def sync(self):
        root = Path(self.workdir)
        total = 0
        count = 0
        pending = []
        directories = {}
        for file in root.rglob("*"):
            info = file.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise SandboxError("Only regular files are permitted in a sandbox mirror.")
            path = _relative(file.relative_to(root).as_posix())
            count += 1
            total += info.st_size
            if (
                count > MAX_FILES
                or total > MAX_STAGED
                or info.st_size > self.limits.max_file_size_mb * MIB
            ):
                raise SandboxError("The sandbox file budget was exceeded.")
            fingerprint = (info.st_ino, info.st_mtime_ns, info.st_size)
            if self.synced.get(path) == fingerprint:
                continue
            if "/" in path:
                directories[ROOT + "/" + path.rsplit("/", 1)[0]] = {"mode": 700}
            pending.append((path, file, fingerprint))
        if directories:
            self.request("POST", self.proxy + "/directories", json=directories)
        for pos in range(0, len(pending), 32):
            batch = pending[pos : pos + 32]
            with ExitStack() as stack:
                parts: list[tuple[str, tuple]] = []
                for path, file, _ in batch:
                    metadata = json.dumps({"path": ROOT + "/" + path, "mode": 600})
                    stream = stack.enter_context(file.open("rb"))
                    parts.append(("metadata", (None, metadata, "application/json")))
                    parts.append(("file", ("asset", stream, "application/octet-stream")))
                self.request("POST", self.proxy + "/files/upload", files=parts, timeout=60)
            for path, _, fingerprint in batch:
                self.synced[path] = fingerprint


@register_sandbox
class OpenSandbox(BaseSandbox):
    name = "opensandbox"
    version = "1.0.0"
    is_isolated = True
    priority = 80

    def __init__(
        self,
        *,
        name: str = "opensandbox",
        origin: str | None = None,
        api_key: str | None = None,
        image: str | None = None,
    ):
        self.name = name
        self._settings = (origin, api_key, image)
        if name != "opensandbox" and self._settings == (None, None, None):
            self._settings = ("", "", "")

    def unavailable_reason(self) -> str:
        try:
            _config(self._settings)
        except SandboxError as exc:
            return str(exc)
        return ""

    def is_available(self) -> bool:
        return not self.unavailable_reason()

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession:
        origin, token, image = _config(self._settings)
        _validate_limits(limits)
        if (
            len(files) > MAX_FILES
            or sum(map(len, files.values())) > MAX_STAGED
            or any(len(data) > limits.max_file_size_mb * MIB for data in files.values())
        ):
            raise SandboxError("The sandbox file budget was exceeded.")
        session = _Session(self, limits, origin, token)
        try:
            for path, data in files.items():
                target = _target(session, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            session.start(image)
            session.sync()
            return session
        except BaseException as exc:
            session.close()
            if isinstance(exc, SandboxError) or not isinstance(exc, Exception):
                raise
            raise SandboxError("OpenSandbox provisioning or file upload failed.") from None

    def exec(self, session, command, *, timeout_s=None):
        allowed, reason = is_command_allowed(command, session.limits)
        if not allowed:
            return ExecResult(command=command, exit_code=126, stderr=reason)
        timeout = session.limits.timeout_s if timeout_s is None else timeout_s
        if (
            not 0 < timeout <= session.limits.timeout_s
            or not command
            or len(command.encode()) > 65536
        ):
            raise SandboxError("Invalid sandbox command or timeout.")
        argv = [
            "python3",
            "-I",
            "-S",
            "-c",
            _LAUNCH,
            str(session.limits.max_processes),
            str(session.limits.max_file_size_mb * MIB),
            command,
        ]
        with session.lock:
            try:
                session.sync()
                result = session.run(command, argv, timeout)
                if result.timed_out:
                    session.close()
                return result
            except httpx.TimeoutException:
                session.close()
                return ExecResult(command=command, exit_code=124, timed_out=True)
            except _ResponseLimit:
                session.close()
                return ExecResult(command=command, exit_code=137, truncated=True)
            except Exception as exc:
                session.close()
                if isinstance(exc, SandboxError):
                    raise
                raise SandboxError("OpenSandbox command failed.") from None

    def read_file(self, session, path, *, max_bytes=200_000):
        with session.lock:
            target = _target(session, path)
            if not target.is_file() or max_bytes < 0:
                raise SandboxError("Invalid sandbox file or size.")
            with target.open("rb") as stream:
                return stream.read(min(MAX_OUTPUT, max_bytes)).decode("utf-8", "replace")

    def write_file(self, session, path, content):
        with session.lock:
            target = _target(session, path)
            data = content.encode()
            if len(data) > min(MAX_STAGED, session.limits.max_file_size_mb * MIB):
                raise SandboxError("The sandbox file budget was exceeded.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            try:
                session.sync()
            except Exception:
                session.close()
                raise SandboxError("OpenSandbox file upload failed.") from None

    def list_dir(self, session, path="."):
        with session.lock:
            root = Path(session.workdir) if path == "." else _target(session, path)
            if not root.is_dir():
                raise SandboxError("Invalid sandbox directory.")
            return sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())

    def destroy(self, session):
        with session.lock:
            try:
                if session.id:
                    session.request("DELETE", session.url, timeout=8)
            except Exception:
                logger.warning(
                    "sandbox.remote_cleanup_failed", provider=self.name, id=session.id
                )
            finally:
                session.client.close()
                shutil.rmtree(session.workdir, ignore_errors=True)
