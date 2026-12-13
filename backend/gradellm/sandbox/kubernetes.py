from __future__ import annotations

import json
import math
import os
import re
import selectors
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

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

_MIB = 1024 * 1024
_MAX_FILES = 2000
_MAX_STAGED = 256 * _MIB
_MAX_OUTPUT = 2 * _MIB
_DNS_LABEL = re.compile(r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?")
_IMAGE = re.compile(r"[a-z0-9][a-z0-9.:/_-]{0,445}@sha256:[a-f0-9]{64}")
_USER = 65532

_PROBE = """
import os
if (os.geteuid(), os.getegid()) != (65532, 65532) or os.getcwd() != '/workspace':
    raise SystemExit(1)
if os.listdir('.') or not os.access('.', os.W_OK) or not os.access('/tmp', os.W_OK):
    raise SystemExit(1)
print('ready')
"""

_UPLOAD = """
import json, os, sys, uuid
src = sys.stdin.buffer
flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
for path, size in json.loads(src.readline()):
    parts = path.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise SystemExit(1)
    parent = os.open('/workspace', flags)
    for part in parts[:-1]:
        try:
            os.mkdir(part, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        child = os.open(part, flags, dir_fd=parent)
        os.close(parent)
        parent = child
    name = '.grade-' + uuid.uuid4().hex
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    with os.fdopen(fd, 'wb') as dest:
        while size:
            chunk = src.read(min(size, 65536))
            if not chunk:
                raise SystemExit(1)
            dest.write(chunk)
            size -= len(chunk)
    os.replace(name, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
    os.close(parent)
print('uploaded')
"""

_EXEC = r"""
import json, os, resource, selectors, signal, subprocess, sys, time
command, timeout, budget, procs, size = json.loads(sys.stdin.buffer.readline())
for key, limit in ((resource.RLIMIT_NPROC, procs), (resource.RLIMIT_FSIZE, size),
                   (resource.RLIMIT_CORE, 0)):
    hard = resource.getrlimit(key)[1]
    value = limit if hard == resource.RLIM_INFINITY else min(hard, limit)
    resource.setrlimit(key, (value, value))
env = {'PATH': '/usr/local/bin:/usr/bin:/bin', 'LANG': 'C.UTF-8', 'HOME': '/workspace',
       'CI': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
deadline = time.monotonic() + timeout
child = subprocess.Popen(['/bin/sh', '-c', command], env=env, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
out, err = bytearray(), bytearray()
status, clipped, expired = 1, False, False
try:
    with selectors.DefaultSelector() as sel:
        sel.register(child.stdout, selectors.EVENT_READ, out)
        sel.register(child.stderr, selectors.EVENT_READ, err)
        while sel.get_map() and not clipped:
            if time.monotonic() >= deadline:
                raise TimeoutError
            for key, _ in sel.select(max(0, deadline - time.monotonic())):
                block = os.read(key.fd, min(65536, budget + 1))
                if not block:
                    sel.unregister(key.fd)
                elif len(block) > budget:
                    key.data.extend(block[:budget])
                    clipped = True
                    break
                else:
                    key.data.extend(block)
                    budget -= len(block)
        status = 137 if clipped else child.wait(timeout=max(0, deadline - time.monotonic()))
except (TimeoutError, subprocess.TimeoutExpired):
    status, expired = 124, True
finally:
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
header = json.dumps([status, expired, clipped, len(out), len(err)]).encode()
sys.stdout.buffer.write(header + b'\n' + out + err)
"""


@dataclass(frozen=True)
class _Config:
    binary: str
    namespace: str
    image: str
    runtime: str
    env: dict[str, str]


def _configuration() -> _Config:
    namespace = os.getenv("GRADELLM_KUBERNETES_NAMESPACE", "")
    image = os.getenv("GRADELLM_KUBERNETES_IMAGE", "")
    runtime = os.getenv("GRADELLM_KUBERNETES_RUNTIME_CLASS", "")
    if os.getenv("GRADELLM_KUBERNETES_ISOLATION_VERIFIED") != "1":
        raise SandboxError(
            "Verify Kubernetes sandbox isolation on the worker before enabling it."
        )
    if (
        not _DNS_LABEL.fullmatch(namespace)
        or namespace == "default"
        or namespace.startswith("kube-")
    ):
        raise SandboxError(
            "Set GRADELLM_KUBERNETES_NAMESPACE to a dedicated sandbox namespace."
        )
    if not _IMAGE.fullmatch(image) or "://" in image:
        raise SandboxError(
            "Pin GRADELLM_KUBERNETES_IMAGE to a trusted image by SHA-256 digest."
        )
    if not _DNS_LABEL.fullmatch(runtime):
        raise SandboxError("Set GRADELLM_KUBERNETES_RUNTIME_CLASS to an isolated runtime.")
    binary = shutil.which("kubectl")
    if not binary or not os.path.isabs(binary):
        raise SandboxError("Install kubectl on the Kubernetes grading worker.")
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/nonexistent"}
    kubeconfig = os.getenv("KUBECONFIG")
    if kubeconfig:
        if not os.path.isabs(kubeconfig) or ":" in kubeconfig or not os.path.isfile(kubeconfig):
            raise SandboxError("Use one absolute path to the worker's trusted kubeconfig.")
        env["KUBECONFIG"] = kubeconfig
    else:
        for name in ("KUBERNETES_SERVICE_HOST", "KUBERNETES_SERVICE_PORT"):
            if not os.getenv(name):
                raise SandboxError(
                    "Configure a worker in the cluster or provide its kubeconfig."
                )
            env[name] = os.environ[name]
    return _Config(binary, namespace, image, runtime, env)


def _kubectl(config, args, *, stdin, timeout, maximum):
    deadline = time.monotonic() + timeout
    argv = [config.binary, "--namespace", config.namespace, *args]
    with subprocess.Popen(
        argv,
        stdin=stdin,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd="/",
        shell=False,
        env=config.env,
        close_fds=True,
    ) as process:
        try:
            data = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TimeoutError
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    if len(data) + len(chunk) > maximum:
                        raise SandboxError("Kubernetes response exceeded its size limit.")
                    data.extend(chunk)
            if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                raise SandboxError(
                    f"Kubernetes {args[0]} failed. Check worker permissions and pod status."
                )
            return bytes(data)
        except subprocess.TimeoutExpired:
            raise TimeoutError from None
        finally:
            if process.poll() is None:
                process.kill()


def _call(config, args, data=b"", *, timeout=10, maximum=_MIB):
    with tempfile.TemporaryFile() as stdin:
        stdin.write(data)
        stdin.seek(0)
        return _kubectl(config, args, stdin=stdin, timeout=timeout, maximum=maximum)


def _pod(config, name, limits):
    cpu = int(limits.cpus * 1000)
    memory = limits.memory_mb
    resources = {
        "cpu": f"{cpu}m" if cpu % 1000 else str(cpu // 1000),
        "memory": f"{memory}Mi" if memory % 1024 else f"{memory // 1024}Gi",
        "ephemeral-storage": "768Mi",
    }
    return {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": name,
            "namespace": config.namespace,
            "labels": {
                "app.kubernetes.io/name": "gradellm-sandbox",
                "gradellm.io/session": name,
            },
        },
        "spec": {
            "runtimeClassName": config.runtime,
            "serviceAccountName": "gradellm-sandbox",
            "automountServiceAccountToken": False,
            "enableServiceLinks": False,
            "restartPolicy": "Never",
            "terminationGracePeriodSeconds": 1,
            "activeDeadlineSeconds": min(3600, 90 + limits.timeout_s * limits.max_commands),
            "dnsPolicy": "None",
            "dnsConfig": {"nameservers": ["127.0.0.1"]},
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": _USER,
                "runAsGroup": _USER,
                "fsGroup": _USER,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "runner",
                    "image": config.image,
                    "imagePullPolicy": "IfNotPresent",
                    "command": ["python3", "-I", "-S", "-c", "import time; time.sleep(3600)"],
                    "workingDir": "/workspace",
                    "securityContext": {
                        "readOnlyRootFilesystem": True,
                        "allowPrivilegeEscalation": False,
                        "capabilities": {"drop": ["ALL"]},
                    },
                    "resources": {"limits": resources, "requests": resources},
                    "volumeMounts": [
                        {"name": "work", "mountPath": "/workspace"},
                        {"name": "temp", "mountPath": "/tmp"},
                    ],
                }
            ],
            "volumes": [
                {"name": "work", "emptyDir": {"sizeLimit": "512Mi"}},
                {"name": "temp", "emptyDir": {"sizeLimit": "128Mi"}},
            ],
        },
    }


def _verify_pod(pod, expected, uid):
    meta = pod["metadata"]
    spec = pod["spec"]
    wanted = expected["spec"]
    containers = spec["containers"]
    if (
        meta.get("uid") != uid
        or meta.get("deletionTimestamp")
        or meta.get("name") != expected["metadata"]["name"]
        or meta.get("namespace") != expected["metadata"]["namespace"]
        or any(spec.get(key) != value for key, value in wanted.items() if key != "containers")
        or len(containers) != 1
        or any(
            containers[0].get(key) != value for key, value in wanted["containers"][0].items()
        )
        or any(
            containers[0].get(key)
            for key in ("env", "envFrom", "args", "lifecycle", "ports", "volumeDevices")
        )
        or any(
            spec.get(key)
            for key in (
                "hostPID",
                "hostIPC",
                "hostNetwork",
                "shareProcessNamespace",
                "initContainers",
                "ephemeralContainers",
                "hostAliases",
            )
        )
    ):
        raise SandboxError(
            "Kubernetes admission changed the sandbox identity or isolation settings."
        )


def _target(root, path):
    if (
        not isinstance(path, str)
        or not path.isprintable()
        or len(path.encode()) > 1024
        or "\\" in path
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise SandboxError("Invalid Kubernetes sandbox file path.")
    target = Path(root) / path
    if target.resolve() != target or (
        target.exists() and target.stat().st_nlink > 1 and not target.is_dir()
    ):
        raise SandboxError("Linked files are unavailable in the sandbox mirror.")
    return target


def _result(command, data, limit):
    header, separator, body = data.partition(b"\n")
    if not separator or len(header) > 128:
        raise SandboxError("Incomplete Kubernetes command result.")
    status, expired, clipped, out, err = json.loads(header)
    if (
        any(type(n) is not int for n in (status, out, err))
        or type(expired) is not bool
        or type(clipped) is not bool
        or min(out, err) < 0
        or len(body) != out + err
        or len(body) > limit
        or (expired and status != 124)
        or (clipped and status != 137)
    ):
        raise SandboxError("Invalid Kubernetes command result.")
    return ExecResult(
        command=command,
        exit_code=status,
        timed_out=expired,
        truncated=clipped,
        stdout=body[:out].decode("utf-8", "ignore"),
        stderr=body[out:].decode("utf-8", "ignore"),
    )


class _Session(SandboxSession):
    def __init__(self, provider, limits, config):
        self.config = config
        self.lock = threading.RLock()
        self.uid = ""
        self.created = False
        self.synced: dict[str, tuple[int, int, int]] = {}
        super().__init__(
            id="gradellm-" + uuid4().hex,
            provider=provider.name,
            limits=limits,
            _backend=provider,
            workdir=os.path.realpath(tempfile.mkdtemp(prefix="gradellm-k8s-")),
        )
        self.pods = f"/api/v1/namespaces/{config.namespace}/pods"
        self.url = self.pods + "/" + self.id
        self.expected = _pod(config, self.id, limits)

    def get(self, path):
        return json.loads(_call(self.config, ["get", "--raw", path]))

    def check_policy(self):
        path = f"/apis/networking.k8s.io/v1/namespaces/{self.config.namespace}/networkpolicies"
        policies = self.get(path)
        directions = set()
        for policy in policies["items"]:
            spec = policy["spec"]
            if spec.get("ingress") or spec.get("egress"):
                raise SandboxError("Remove all network allow rules from the sandbox namespace.")
            if spec.get("podSelector") == {}:
                directions.update(spec.get("policyTypes", []))
        if policies.get("metadata", {}).get("continue") or directions != {"Ingress", "Egress"}:
            raise SandboxError(
                "Kubernetes requires namespace-wide deny-all ingress and egress."
            )

    def argv(self, program):
        return [
            "exec",
            "-i",
            "-q",
            self.id,
            "-c",
            "runner",
            "--",
            "python3",
            "-I",
            "-S",
            "-c",
            program,
        ]

    def start(self):
        self.check_policy()
        self.created = True
        pod = json.loads(
            _call(
                self.config,
                ["create", "--raw", self.pods, "-f", "-"],
                json.dumps(self.expected).encode(),
                timeout=20,
            )
        )
        self.uid = pod["metadata"]["uid"]
        if not self.uid:
            raise SandboxError("Kubernetes did not return the pod UID.")
        deadline = time.monotonic() + 60
        while True:
            _verify_pod(pod, self.expected, self.uid)
            status = pod.get("status", {})
            if status.get("phase") in {"Failed", "Succeeded", "Unknown"}:
                raise SandboxError("Kubernetes sandbox stopped during startup.")
            if status.get("phase") == "Running" and any(
                row.get("type") == "Ready" and row.get("status") == "True"
                for row in status.get("conditions", [])
            ):
                break
            if time.monotonic() >= deadline:
                raise SandboxError("Kubernetes sandbox did not become ready in time.")
            time.sleep(0.5)
            pod = self.get(self.url)
        self.check_policy()
        if _call(self.config, self.argv(_PROBE), maximum=1024).strip() != b"ready":
            raise SandboxError(
                "Kubernetes image must run as 65532 with an empty writable /workspace."
            )

    def verify(self):
        self.check_policy()
        pod = self.get(self.url)
        _verify_pod(pod, self.expected, self.uid)
        if pod.get("status", {}).get("phase") != "Running":
            raise SandboxError("Kubernetes sandbox is no longer running.")

    def sync(self):
        pending = []
        count = total = 0
        root = Path(self.workdir)
        for file in root.rglob("*"):
            info = file.lstat()
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise SandboxError("Only regular files may be staged.")
            path = file.relative_to(root).as_posix()
            _target(root, path)
            count += 1
            total += info.st_size
            if (
                count > _MAX_FILES
                or total > _MAX_STAGED
                or info.st_size > self.limits.max_file_size_mb * _MIB
            ):
                raise SandboxError("Kubernetes file budget exceeded.")
            stamp = (info.st_ino, info.st_mtime_ns, info.st_size)
            if self.synced.get(path) != stamp:
                pending.append((path, stamp))
        if not pending:
            return
        with tempfile.TemporaryFile() as data:
            data.write(
                json.dumps([(path, stamp[2]) for path, stamp in pending]).encode() + b"\n"
            )
            for path, stamp in pending:
                with _target(root, path).open("rb") as source:
                    remaining = stamp[2]
                    while remaining:
                        chunk = source.read(min(remaining, 65536))
                        if not chunk:
                            raise SandboxError("A staged file changed during upload.")
                        data.write(chunk)
                        remaining -= len(chunk)
            data.seek(0)
            result = _kubectl(
                self.config, self.argv(_UPLOAD), stdin=data, timeout=60, maximum=1024
            )
            if result.strip() != b"uploaded":
                raise SandboxError("Kubernetes file upload was not confirmed.")
        self.synced.update(pending)

    def delete(self):
        if not self.created:
            return
        if not self.uid:
            meta = self.get(self.url)["metadata"]
            if meta.get("labels", {}).get("gradellm.io/session") != self.id:
                return
            self.uid = meta["uid"]
        if self.uid:
            body = {
                "kind": "DeleteOptions",
                "apiVersion": "v1",
                "gracePeriodSeconds": 1,
                "preconditions": {"uid": self.uid},
            }
            _call(
                self.config, ["delete", "--raw", self.url, "-f", "-"], json.dumps(body).encode()
            )


@register_sandbox
class KubernetesSandbox(BaseSandbox):
    name = "kubernetes"
    version = "1.0.0"
    is_isolated = True
    priority = 75

    def unavailable_reason(self):
        try:
            _configuration()
        except SandboxError as exc:
            return str(exc)
        return ""

    def is_available(self):
        return not self.unavailable_reason()

    def create(self, *, files: dict[str, bytes], limits: SandboxLimits) -> SandboxSession:
        config = _configuration()
        ints = (
            limits.memory_mb,
            limits.timeout_s,
            limits.max_commands,
            limits.max_output_bytes,
            limits.max_file_size_mb,
            limits.max_processes,
        )
        if (
            limits.network
            or any(type(n) is not int or n <= 0 for n in ints)
            or not math.isfinite(limits.cpus)
            or not 0.001 <= limits.cpus <= 128
            or limits.timeout_s > 3600
            or limits.memory_mb > 524288
        ):
            raise SandboxError("Kubernetes requires positive limits and offline execution.")
        if (
            len(files) > _MAX_FILES
            or sum(map(len, files.values())) > _MAX_STAGED
            or any(len(data) > limits.max_file_size_mb * _MIB for data in files.values())
        ):
            raise SandboxError("Kubernetes file budget exceeded.")
        session = _Session(self, limits, config)
        try:
            for path, data in files.items():
                target = _target(session.workdir, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            session.start()
            session.sync()
            return session
        except BaseException as exc:
            session.close()
            if isinstance(exc, SandboxError) or not isinstance(exc, Exception):
                raise
            raise SandboxError("Kubernetes provisioning or file upload failed.") from None

    def exec(self, session, command, *, timeout_s=None):
        allowed, reason = is_command_allowed(command, session.limits)
        if not allowed:
            return ExecResult(command=command, exit_code=126, stderr=reason)
        timeout = session.limits.timeout_s if timeout_s is None else timeout_s
        if (
            type(timeout) is not int
            or not 0 < timeout <= session.limits.timeout_s
            or not command
            or len(command.encode()) > 65536
            or "\0" in command
        ):
            raise SandboxError("Invalid Kubernetes command or timeout.")
        limit = min(_MAX_OUTPUT, session.limits.max_output_bytes)
        payload = [
            command,
            timeout,
            limit,
            session.limits.max_processes,
            session.limits.max_file_size_mb * _MIB,
        ]
        with session.lock:
            try:
                session.verify()
                session.sync()
                start = time.monotonic()
                data = _call(
                    session.config,
                    session.argv(_EXEC),
                    json.dumps(payload).encode() + b"\n",
                    timeout=timeout + 5,
                    maximum=limit + 129,
                )
                result = _result(command, data, limit)
                result.duration_ms = int((time.monotonic() - start) * 1000)
                if result.timed_out or result.truncated:
                    session.close()
                return result
            except TimeoutError:
                session.close()
                return ExecResult(command=command, exit_code=124, timed_out=True)
            except Exception as exc:
                session.close()
                if isinstance(exc, SandboxError):
                    raise
                raise SandboxError("Kubernetes command transport failed.") from None

    def read_file(self, session, path, *, max_bytes=200_000):
        with session.lock:
            file = _target(session.workdir, path)
            if not file.is_file() or max_bytes < 0:
                raise SandboxError("Invalid Kubernetes file or size.")
            with file.open("rb") as stream:
                return stream.read(min(max_bytes, _MAX_OUTPUT)).decode("utf-8", "replace")

    def write_file(self, session, path, content):
        with session.lock:
            file = _target(session.workdir, path)
            data = content.encode()
            if len(data) > min(_MAX_STAGED, session.limits.max_file_size_mb * _MIB):
                raise SandboxError("Kubernetes file budget exceeded.")
            try:
                session.verify()
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
                session.sync()
            except Exception:
                session.close()
                raise SandboxError("Kubernetes file upload failed.") from None

    def list_dir(self, session, path="."):
        with session.lock:
            root = Path(session.workdir) if path == "." else _target(session.workdir, path)
            if not root.is_dir():
                raise SandboxError("Invalid Kubernetes sandbox directory.")
            return sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())

    def destroy(self, session):
        with session.lock:
            try:
                session.delete()
            except Exception:
                logger.warning("sandbox.kubernetes_cleanup_failed", pod=session.id)
            finally:
                shutil.rmtree(session.workdir, ignore_errors=True)
