from __future__ import annotations

import re
from typing import Any

from gradellm.core.enums import EvidenceKind
from gradellm.workers.base import AssetView, WorkerContext

_WORD_RE = re.compile(r"\b[\w'-]+\b", re.UNICODE)


def text_facts(text: str) -> dict:
    lines = text.splitlines()
    words = _WORD_RE.findall(text)
    non_blank = [line for line in lines if line.strip()]
    return {
        "length": len(text),
        "line_count": len(lines),
        "non_blank_line_count": len(non_blank),
        "word_count": len(words),
        "char_count": len(text),
        "has_content": bool(text.strip()),
        "first_line": lines[0] if lines else "",
        "content": text,
    }


def asset_facts(asset: AssetView) -> dict:
    facts: dict[str, Any] = {
        "id": asset.id,
        "path": asset.path,
        "name": asset.path.rsplit("/", 1)[-1],
        "extension": ("." + asset.path.rsplit(".", 1)[-1]) if "." in asset.path else "",
        "kind": asset.kind,
        "mime_type": asset.mime_type,
        "language": asset.language,
        "size_bytes": asset.size_bytes,
        "content_hash": asset.content_hash,
    }
    facts.update(asset.detected or {})
    if asset.text:
        facts["text"] = text_facts(asset.text)
    return facts


def submission_facts(ctx: WorkerContext) -> dict:
    return {
        "asset_count": len(ctx.assets),
        "files": [a.path for a in ctx.assets],
        "filenames": [a.path.rsplit("/", 1)[-1] for a in ctx.assets],
        "kinds": sorted({a.kind for a in ctx.assets}),
        "languages": sorted({a.language for a in ctx.assets if a.language}),
        "total_bytes": sum(a.size_bytes for a in ctx.assets),
    }


def evidence_facts(evidence_rows) -> dict:
    facts: dict[str, Any] = {}
    violations: list[str] = []
    satisfactions: list[str] = []

    for row in evidence_rows:
        value = row.value or {}
        if row.kind == EvidenceKind.METRIC:
            extracted: Any = value.get("value")
        elif row.kind == EvidenceKind.JUDGMENT:
            extracted = value.get("score")
        else:
            extracted = value if value else row.summary

        _nest(facts, row.key, extracted)

        if row.kind == EvidenceKind.VIOLATION:
            violations.append(row.key)
        elif row.kind == EvidenceKind.SATISFACTION:
            satisfactions.append(row.key)

    facts["_violations"] = violations
    facts["_satisfactions"] = satisfactions
    return facts


def _nest(target: dict, dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if not isinstance(existing, dict):
            existing = {}
            cursor[part] = existing
        cursor = existing

    leaf = parts[-1]
    if leaf in cursor:
        current = cursor[leaf]
        if isinstance(current, list):
            current.append(value)
        else:
            cursor[leaf] = [current, value]
    else:
        cursor[leaf] = value


def build_facts(ctx: WorkerContext, evidence_rows=()) -> dict:
    facts: dict[str, Any] = {
        "submission": submission_facts(ctx),
        "evidence": evidence_facts(evidence_rows),
        "config": dict(ctx.config or {}),
        "judge_mode": ctx.judge_mode,
    }
    if ctx.asset is not None:
        facts["asset"] = asset_facts(ctx.asset)
        facts.update({"text": facts["asset"].get("text", {})})
    if ctx.criterion is not None:
        facts["criterion"] = {
            "key": ctx.criterion.key,
            "title": ctx.criterion.title,
            "weight": ctx.criterion.weight,
        }
    facts["upstream"] = dict(ctx.upstream or {})
    return facts
