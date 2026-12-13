from __future__ import annotations

import re
from dataclasses import dataclass

REFUSAL_WINDOW = 400

REFUSAL_FINISH_REASONS = frozenset({"refusal", "content_filter", "safety"})

_REFUSAL_PATTERNS = tuple(
    re.compile(source, re.IGNORECASE)
    for source in (
        r"\bi (?:can(?:no|')?t|cannot|am not able to|'m not able to"
        r"|am unable to|'m unable to)\b"
        r"[^.\n]{0,40}\b(help|assist|comply|provide|do that|continue|grade|evaluate|assess)\b",
        r"\bi (?:will not|won'?t|must decline|have to decline|'m going to decline)\b",
        r"\bi'?m sorry,? but\b",
        r"\bsorry,? (?:but )?i (?:can(?:no|')?t|cannot)\b",
        r"\bas an ai\b[^.\n]{0,60}\b(cannot|can'?t|unable|not able)\b",
        r"\bi (?:do not|don'?t) (?:feel comfortable|think i should)\b",
        r"\bthis (?:request|content) violates\b",
        r"\bi'?m not going to\b",
    )
)


@dataclass(frozen=True, slots=True)
class Refusal:
    reason: str
    evidence: str


def looks_like_refusal(
    text: str, *, parsed: dict | None = None, finish_reason: str = ""
) -> Refusal | None:
    if isinstance(parsed, dict) and _has_number(parsed.get("score")):
        return None

    if finish_reason.lower() in REFUSAL_FINISH_REASONS:
        return Refusal(
            reason="the provider stopped the response on policy grounds",
            evidence=f"finish_reason={finish_reason}",
        )

    head = text[:REFUSAL_WINDOW]
    for pattern in _REFUSAL_PATTERNS:
        if pattern.search(head):
            return Refusal(
                reason="the model declined to answer", evidence=pattern.pattern[:120]
            )
    return None


def _has_number(value: object) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int | float):
        return True
    try:
        float(str(value))
    except (TypeError, ValueError):
        return False
    return True


CRITICAL_FIELDS = frozenset({"score", "confidence"})

_JSON_TYPES: dict[str, type | tuple[type, ...]] = {
    "object": dict,
    "array": list,
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
}


@dataclass(frozen=True, slots=True)
class SchemaIssue:
    field: str
    problem: str
    critical: bool


def check_schema(payload: object, schema: dict | None) -> list[SchemaIssue]:
    if not schema:
        return []

    expected = _JSON_TYPES.get(str(schema.get("type", "object")))
    if expected is not None and not isinstance(payload, expected):
        return [
            SchemaIssue(
                field="",
                problem=f"the response is {type(payload).__name__}, not {schema.get('type')}",
                critical=True,
            )
        ]
    if not isinstance(payload, dict):
        return []

    issues: list[SchemaIssue] = []
    properties = schema.get("properties") or {}

    for name in schema.get("required") or []:
        if name not in payload:
            issues.append(
                SchemaIssue(name, "required by the schema and absent", name in CRITICAL_FIELDS)
            )

    for name, spec in properties.items():
        if name not in payload:
            continue
        declared = _JSON_TYPES.get(str(spec.get("type", "")))
        if declared is not None and not _matches(payload[name], declared):
            issues.append(
                SchemaIssue(
                    name,
                    f"is {type(payload[name]).__name__}, not {spec.get('type')}",
                    name in CRITICAL_FIELDS,
                )
            )

    if schema.get("additionalProperties") is False:
        for name in payload:
            if name not in properties:
                issues.append(SchemaIssue(name, "not declared by the schema", False))

    return issues


def _matches(value: object, declared: type | tuple[type, ...]) -> bool:
    if isinstance(value, bool):
        return declared is bool
    return isinstance(value, declared)


__all__ = [
    "CRITICAL_FIELDS",
    "REFUSAL_FINISH_REASONS",
    "REFUSAL_WINDOW",
    "Refusal",
    "SchemaIssue",
    "check_schema",
    "looks_like_refusal",
]
