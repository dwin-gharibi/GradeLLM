from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import structlog
import yaml
from jsonpath_ng.ext import parse as jsonpath_parse

from gradellm.core.enums import Severity
from gradellm.core.exceptions import RuleError
from gradellm.core.registry import Registry

logger = structlog.get_logger(__name__)

MISSING = object()


def _as_number(value: Any) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError as exc:
            raise RuleError(f"cannot compare non-numeric value {value!r}") from exc
    if isinstance(value, list | dict):
        return float(len(value))
    raise RuleError(f"cannot compare value of type {type(value).__name__}")


def _iterable(value: Any) -> list:
    if value is MISSING or value is None:
        return []
    if isinstance(value, dict):
        return list(value.keys())
    if isinstance(value, list | tuple | set):
        return list(value)
    return [value]


OPERATORS: Registry[Callable[[Any, Any], bool]] = Registry("rule operator")

_BUILTIN_OPERATORS: dict[str, Callable[[Any, Any], bool]] = {
    "eq": lambda left, right: left == right,
    "ne": lambda left, right: left != right,
    "gt": lambda left, right: _as_number(left) > _as_number(right),
    "gte": lambda left, right: _as_number(left) >= _as_number(right),
    "lt": lambda left, right: _as_number(left) < _as_number(right),
    "lte": lambda left, right: _as_number(left) <= _as_number(right),
    "between": lambda left, right: (
        _as_number(right[0]) <= _as_number(left) <= _as_number(right[1])
    ),
    "in": lambda left, right: left in _iterable(right),
    "not_in": lambda left, right: left not in _iterable(right),
    "contains": lambda left, right: (
        right in _iterable(left) or (isinstance(left, str) and str(right) in left)
    ),
    "not_contains": lambda left, right: (
        not (right in _iterable(left) or (isinstance(left, str) and str(right) in left))
    ),
    "matches": lambda left, right: bool(re.search(str(right), str(left or ""), re.M)),
    "not_matches": lambda left, right: not re.search(str(right), str(left or ""), re.M),
    "exists": lambda left, right: (left is not MISSING and left is not None) == bool(right),
    "empty": lambda left, right: (not _iterable(left)) == bool(right),
    "length_gte": lambda left, right: len(_iterable(left)) >= int(right),
    "length_lte": lambda left, right: len(_iterable(left)) <= int(right),
    "word_count_gte": lambda left, right: len(str(left or "").split()) >= int(right),
    "word_count_lte": lambda left, right: len(str(left or "").split()) <= int(right),
    "starts_with": lambda left, right: str(left or "").startswith(str(right)),
    "ends_with": lambda left, right: str(left or "").endswith(str(right)),
    "any_matches": lambda left, right: any(
        re.search(str(right), str(item), re.M) for item in _iterable(left)
    ),
    "all_match": lambda left, right: (
        bool(_iterable(left))
        and all(re.search(str(right), str(item), re.M) for item in _iterable(left))
    ),
}

for _name, _fn in _BUILTIN_OPERATORS.items():
    OPERATORS.register(_name, _fn)

RESERVED_KEYS = frozenset({"fact", "jsonpath", "all", "any", "none", "not"})


class FactBundle:
    def __init__(self, data: dict) -> None:
        self._data = data

    def get(self, path: str) -> Any:
        current: Any = self._data
        for part in path.split("."):
            if isinstance(current, dict):
                if part not in current:
                    return MISSING
                current = current[part]
            elif isinstance(current, list | tuple):
                try:
                    current = current[int(part)]
                except (ValueError, IndexError):
                    return MISSING
            else:
                return MISSING
        return current

    def jsonpath(self, expression: str) -> list:
        try:
            matches = jsonpath_parse(expression).find(self._data)
        except Exception as exc:
            raise RuleError(f"invalid jsonpath {expression!r}: {exc}") from exc
        return [m.value for m in matches]

    def as_dict(self) -> dict:
        return self._data

    def keys(self) -> list[str]:
        return sorted(self._data)


@dataclass(slots=True)
class Rule:
    id: str
    when: dict | None = None
    assert_: dict = field(default_factory=dict)
    criterion: str | None = None
    severity: str = Severity.MEDIUM
    message: str = ""
    success_message: str = ""
    weight: float = 1.0
    locator: dict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    enabled: bool = True

    @classmethod
    def from_dict(cls, payload: dict) -> Rule:
        if "id" not in payload:
            raise RuleError(f"rule is missing an 'id': {payload!r}")
        assertion = payload.get("assert") or payload.get("assert_") or {}
        if not assertion:
            raise RuleError(f"rule {payload['id']!r} has no 'assert' block")
        return cls(
            id=payload["id"],
            when=payload.get("when"),
            assert_=assertion,
            criterion=payload.get("criterion"),
            severity=payload.get("severity", Severity.MEDIUM),
            message=payload.get("message", ""),
            success_message=payload.get("success_message", ""),
            weight=float(payload.get("weight", 1.0)),
            locator=payload.get("locator", {}),
            tags=list(payload.get("tags", [])),
            enabled=bool(payload.get("enabled", True)),
        )


@dataclass(slots=True)
class RuleOutcome:
    rule: Rule
    applicable: bool
    passed: bool
    detail: dict = field(default_factory=dict)


def load_rules(source: str | list | dict) -> list[Rule]:
    if isinstance(source, str):
        parsed = yaml.safe_load(source) or []
    else:
        parsed = source

    if isinstance(parsed, dict):
        parsed = parsed.get("rules", [])
    if not isinstance(parsed, list):
        raise RuleError("rule source must be a list or a mapping with a 'rules' key")
    return [Rule.from_dict(item) for item in parsed]


class RuleEvaluator:
    MAX_DEPTH = 24

    def __init__(self, facts: FactBundle) -> None:
        self.facts = facts

    def evaluate(self, condition: dict | list | bool | None, depth: int = 0) -> bool:
        if condition is None:
            return True
        if isinstance(condition, bool):
            return condition
        if depth > self.MAX_DEPTH:
            raise RuleError("rule nesting exceeds the maximum depth")
        if isinstance(condition, list):
            return all(self.evaluate(item, depth + 1) for item in condition)
        if not isinstance(condition, dict):
            raise RuleError(f"unsupported condition: {condition!r}")

        if "all" in condition:
            return all(self.evaluate(c, depth + 1) for c in condition["all"])
        if "any" in condition:
            return any(self.evaluate(c, depth + 1) for c in condition["any"])
        if "none" in condition:
            return not any(self.evaluate(c, depth + 1) for c in condition["none"])
        if "not" in condition:
            return not self.evaluate(condition["not"], depth + 1)

        return self._evaluate_leaf(condition)

    def _evaluate_leaf(self, condition: dict) -> bool:
        if "jsonpath" in condition:
            left: Any = self.facts.jsonpath(condition["jsonpath"])
        elif "fact" in condition:
            left = self.facts.get(condition["fact"])
        else:
            raise RuleError(f"condition needs a 'fact' or 'jsonpath' key: {condition!r}")

        operators = [k for k in condition if k not in RESERVED_KEYS]
        if not operators:
            return bool(left) and left is not MISSING

        for name in operators:
            operator = OPERATORS.try_get(name)
            if operator is None:
                raise RuleError(f"unknown operator {name!r}; available: {OPERATORS.names()}")
            expected = condition[name]
            if left is MISSING and name not in ("exists", "empty", "not_contains", "not_in"):
                return False
            try:
                if not operator(left, expected):
                    return False
            except RuleError:
                raise
            except Exception as exc:
                raise RuleError(
                    f"operator {name!r} failed on {left!r} vs {expected!r}: {exc}"
                ) from exc
        return True


def evaluate_rules(rules: list[Rule], facts: dict) -> list[RuleOutcome]:
    bundle = FactBundle(facts)
    evaluator = RuleEvaluator(bundle)
    outcomes: list[RuleOutcome] = []

    for rule in rules:
        if not rule.enabled:
            continue
        try:
            applicable = evaluator.evaluate(rule.when)
        except RuleError as exc:
            logger.warning("rule.when_failed", rule=rule.id, error=str(exc))
            outcomes.append(
                RuleOutcome(
                    rule=rule, applicable=False, passed=False, detail={"error": str(exc)}
                )
            )
            continue

        if not applicable:
            outcomes.append(RuleOutcome(rule=rule, applicable=False, passed=True))
            continue

        try:
            passed = evaluator.evaluate(rule.assert_)
            detail: dict = {}
        except RuleError as exc:
            logger.warning("rule.assert_failed", rule=rule.id, error=str(exc))
            passed = False
            detail = {"error": str(exc)}

        outcomes.append(RuleOutcome(rule=rule, applicable=True, passed=passed, detail=detail))

    return outcomes
