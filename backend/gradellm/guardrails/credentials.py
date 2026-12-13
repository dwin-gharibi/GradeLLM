from __future__ import annotations

import re
from dataclasses import dataclass

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anthropic_key", re.compile(r"sk-ant-[\w-]{20,}")),
    ("openai_key", re.compile(r"\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}")),
    ("openrouter_key", re.compile(r"sk-or-v\d-[A-Za-z0-9]{32,}")),
    ("google_key", re.compile(r"\bAIza[A-Za-z0-9_-]{35}\b")),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b")),
    (
        "aws_secret_access_key",
        re.compile(r"(?i)aws_secret_access_key\s*[=:]\s*[\"']?([A-Za-z0-9/+=]{40})[\"']?"),
    ),
    ("github_token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack_token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b")),
    ("gradellm_key", re.compile(r"\bglm_[A-Za-z0-9_-]{20,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    (
        "json_web_token",
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"),
    ),
    (
        "connection_string_password",
        re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:([^\s:/@]{3,})@[^\s/]+"),
    ),
    (
        "assigned_secret",
        re.compile(
            r"(?i)\b\w*(?:api[_-]?key|secret|passwd|password|access[_-]?token|auth[_-]?token)\w*"
            r"\s*[=:]\s*[\"']?([A-Za-z0-9/+_=-]{16,})[\"']?"
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start


def detect(text: str) -> list[Finding]:
    found: list[Finding] = []
    for kind, pattern in _PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span(1) if match.groups() else match.span()
            found.append(Finding(kind=kind, start=start, end=end))
    return _resolve_overlaps(found)


def _resolve_overlaps(findings: list[Finding]) -> list[Finding]:
    ordered = sorted(findings, key=lambda f: (f.start, -f.length))
    kept: list[Finding] = []
    for finding in ordered:
        if kept and finding.start < kept[-1].end:
            continue
        kept.append(finding)
    return kept


def redact(text: str, findings: list[Finding], template: str) -> str:
    if not findings:
        return text
    out: list[str] = []
    cursor = 0
    for finding in findings:
        out.append(text[cursor : finding.start])
        out.append(template.format(kind=finding.kind))
        cursor = finding.end
    out.append(text[cursor:])
    return "".join(out)


def counts(findings: list[Finding]) -> dict[str, int]:
    tally: dict[str, int] = {}
    for finding in findings:
        tally[finding.kind] = tally.get(finding.kind, 0) + 1
    return tally


__all__ = ["Finding", "counts", "detect", "redact"]
