from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ADDED = "added"
REMOVED = "removed"
CHANGED = "changed"


@dataclass(frozen=True, slots=True)
class Change:
    path: str
    kind: str
    before: Any = None
    after: Any = None

    def as_dict(self) -> dict:
        return {
            "path": self.path,
            "kind": self.kind,
            "before": self.before,
            "after": self.after,
        }

    def describe(self) -> str:
        if self.kind == ADDED:
            return f"{self.path}: set to {self.after!r}"
        if self.kind == REMOVED:
            return f"{self.path}: unset (was {self.before!r}, now inherited)"
        return f"{self.path}: {self.before!r} -> {self.after!r}"


def diff_configs(before: dict, after: dict, *, prefix: str = "") -> list[Change]:
    changes: list[Change] = []
    for key in sorted(set(before) | set(after)):
        path = f"{prefix}{key}"
        in_before, in_after = key in before, key in after
        old, new = before.get(key), after.get(key)

        if isinstance(old, dict) and isinstance(new, dict):
            changes.extend(diff_configs(old, new, prefix=f"{path}."))
            continue

        if in_before and not in_after:
            if isinstance(old, dict):
                changes.extend(diff_configs(old, {}, prefix=f"{path}."))
            else:
                changes.append(Change(path=path, kind=REMOVED, before=old))
        elif in_after and not in_before:
            if isinstance(new, dict):
                changes.extend(diff_configs({}, new, prefix=f"{path}."))
            else:
                changes.append(Change(path=path, kind=ADDED, after=new))
        elif old != new:
            changes.append(Change(path=path, kind=CHANGED, before=old, after=new))

    return changes


def as_dicts(changes: list[Change]) -> list[dict]:
    return [change.as_dict() for change in changes]


def summarise(changes: list[Change], limit: int = 6) -> str:
    if not changes:
        return "no changes"
    head = "; ".join(change.describe() for change in changes[:limit])
    remainder = len(changes) - limit
    return f"{head}; and {remainder} more" if remainder > 0 else head
