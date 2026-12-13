from __future__ import annotations

import os
import posixpath
import threading
from typing import Any

import structlog
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.backends.protocol import (
    DeleteResult,
    EditResult,
    ExecuteResponse,
    GlobResult,
    GrepResult,
    LsResult,
    ReadResult,
    SandboxBackendProtocol,
    WriteResult,
)

from gradellm.sandbox.base import SandboxSession

logger = structlog.get_logger(__name__)

PROBE_DIR = "gradellm_probe"

TRANSCRIPT_RESULT_LIMIT = 8000


class SandboxSessionBackend(FilesystemBackend, SandboxBackendProtocol):
    def __init__(
        self,
        session: SandboxSession,
        *,
        transcript: list[dict] | None = None,
        probe_dir: str = PROBE_DIR,
    ) -> None:
        super().__init__(root_dir=session.workdir, virtual_mode=True)
        self.session = session
        self.probe_dir = probe_dir.strip("/")
        self.transcript: list[dict] = transcript if transcript is not None else []
        self._lock = threading.Lock()

    def for_session(self, session: SandboxSession) -> SandboxSessionBackend:
        backend = SandboxSessionBackend(session, transcript=self.transcript)
        backend._lock = self._lock
        return backend

    @property
    def id(self) -> str:
        return self.session.id

    @property
    def provider(self) -> str:
        return self.session.provider

    def record(self, tool: str, arguments: dict, result: str, *, ok: bool = True) -> str:
        with self._lock:
            self.transcript.append(
                {
                    "index": len(self.transcript),
                    "tool": tool,
                    "arguments": arguments,
                    "result": result[:TRANSCRIPT_RESULT_LIMIT],
                    "ok": ok,
                }
            )
        return result

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        result = self.session.exec(command, timeout_s=timeout)
        output = result.summary()
        self.record("run_command", {"command": command}, output, ok=result.ok)
        return ExecuteResponse(
            output=output,
            exit_code=result.exit_code,
            truncated=result.truncated,
        )

    def read(self, file_path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        result = super().read(file_path, offset, limit)
        summary = result.error or _read_preview(result)
        self.record(
            "read_file",
            {"path": file_path, "offset": offset, "limit": limit},
            summary,
            ok=result.error is None,
        )
        return result

    def ls(self, path: str) -> LsResult:
        result = super().ls(path)
        entries = [entry.get("path", "") for entry in result.entries or []]
        self.record(
            "ls",
            {"path": path},
            result.error or "\n".join(entries) or "(empty)",
            ok=result.error is None,
        )
        return result

    def grep(
        self, pattern: str, path: str | None = None, glob: str | None = None, **kwargs: Any
    ):
        result: GrepResult = super().grep(pattern, path, glob, **kwargs)
        matches = result.matches or []
        self.record(
            "grep",
            {"pattern": pattern, "path": path, "glob": glob},
            result.error or f"{len(matches)} match(es)",
            ok=result.error is None,
        )
        return result

    def glob(self, pattern: str, path: str | None = None) -> GlobResult:
        result = super().glob(pattern, path)
        self.record(
            "glob",
            {"pattern": pattern, "path": path},
            result.error or "\n".join(result.matches or []) or "(no matches)",
            ok=result.error is None,
        )
        return result

    def write(self, file_path: str, content: str) -> WriteResult:
        refusal = self._refuse_outside_probe(file_path, "write")
        if refusal:
            self.record("write_file", {"path": file_path}, refusal, ok=False)
            return WriteResult(error=refusal)
        result = super().write(file_path, content)
        self.record(
            "write_file",
            {"path": file_path, "bytes": len(content)},
            result.error or f"wrote {result.path}",
            ok=result.error is None,
        )
        return result

    def edit(
        self,
        file_path: str,
        old_string: str,
        new_string: str,
        replace_all: bool = False,
    ) -> EditResult:
        refusal = self._refuse_outside_probe(file_path, "edit")
        if refusal:
            self.record("edit_file", {"path": file_path}, refusal, ok=False)
            return EditResult(error=refusal)
        result = super().edit(file_path, old_string, new_string, replace_all)
        self.record(
            "edit_file",
            {"path": file_path},
            result.error or f"edited {result.path}",
            ok=result.error is None,
        )
        return result

    def delete(self, file_path: str) -> DeleteResult:
        refusal = self._refuse_outside_probe(file_path, "delete")
        if refusal:
            self.record("delete", {"path": file_path}, refusal, ok=False)
            return DeleteResult(error=refusal)
        result = super().delete(file_path)
        self.record(
            "delete",
            {"path": file_path},
            result.error or f"deleted {result.path}",
            ok=result.error is None,
        )
        return result

    def probe_path(self, path: str) -> str:
        cleaned = _normalise(path)
        if cleaned == self.probe_dir or cleaned.startswith(f"{self.probe_dir}/"):
            return f"/{cleaned}"
        return f"/{self.probe_dir}/{cleaned}"

    def _refuse_outside_probe(self, file_path: str, operation: str) -> str:
        cleaned = _normalise(file_path)
        if cleaned == self.probe_dir or cleaned.startswith(f"{self.probe_dir}/"):
            probe_root = os.path.realpath(os.path.join(self.session.workdir, self.probe_dir))
            target_real = os.path.realpath(os.path.join(self.session.workdir, cleaned))
            if target_real == probe_root or target_real.startswith(probe_root + os.sep):
                return ""
            return f"refused: {operation} resolves via symlink outside {self.probe_dir}/."
        return (
            f"refused: {operation} outside {self.probe_dir}/ is not permitted. "
            f"The submission is evidence and must not be modified; put your own "
            f"files under {self.probe_dir}/ instead."
        )


def _normalise(path: str) -> str:
    collapsed = posixpath.normpath(str(path).strip().replace("\\", "/").lstrip("/"))
    return "" if collapsed == "." else collapsed


def _read_preview(result: ReadResult, limit: int = 400) -> str:
    data = result.file_data or {}
    content = str(data.get("content", ""))
    lines = result.total_lines
    header = f"({lines} line(s))\n" if lines is not None else ""
    return f"{header}{content[:limit]}"


__all__ = ["PROBE_DIR", "SandboxSessionBackend"]
