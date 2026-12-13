from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Generic, TypeVar

T = TypeVar("T")


class RegistryError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Registration(Generic[T]):
    name: str
    obj: T
    version: str = "0.0.0"
    replaces: str | None = None
    metadata: dict = field(default_factory=dict)

    @property
    def qualified_name(self) -> str:
        return f"{self.name}@{self.version}"


class Registry(Generic[T]):
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self._items: dict[str, Registration[T]] = {}
        self._lock = threading.RLock()

    def register(
        self,
        name: str,
        obj: T,
        *,
        version: str = "0.0.0",
        replaces: str | None = None,
        override: bool = False,
        **metadata: object,
    ) -> Registration[T]:
        with self._lock:
            if name in self._items and not override:
                existing = self._items[name]
                raise RegistryError(
                    f"{self.kind} {name!r} is already registered "
                    f"(as {existing.qualified_name}). "
                    f"Pass override=True to replace it."
                )
            registration = Registration(
                name=name,
                obj=obj,
                version=version,
                replaces=replaces,
                metadata=dict(metadata),
            )
            self._items[name] = registration
            return registration

    def decorator(
        self, name: str, *, version: str = "0.0.0", **metadata: object
    ) -> Callable[[T], T]:
        def wrap(obj: T) -> T:
            self.register(name, obj, version=version, **metadata)
            return obj

        return wrap

    def unregister(self, name: str) -> None:
        with self._lock:
            self._items.pop(name, None)

    def get(self, name: str) -> T:
        try:
            return self._items[name].obj
        except KeyError:
            raise RegistryError(
                f"unknown {self.kind}: {name!r}. Available: {sorted(self._items)}"
            ) from None

    def try_get(self, name: str) -> T | None:
        entry = self._items.get(name)
        return entry.obj if entry else None

    def registration(self, name: str) -> Registration[T]:
        try:
            return self._items[name]
        except KeyError:
            raise RegistryError(f"unknown {self.kind}: {name!r}") from None

    def names(self) -> list[str]:
        return sorted(self._items)

    def all(self) -> list[T]:
        return [entry.obj for entry in self._items.values()]

    def registrations(self) -> list[Registration[T]]:
        return list(self._items.values())

    def filter(self, predicate: Callable[[T], bool]) -> list[T]:
        return [entry.obj for entry in self._items.values() if predicate(entry.obj)]

    def __contains__(self, name: object) -> bool:
        return name in self._items

    def __iter__(self) -> Iterator[T]:
        return iter(self.all())

    def __len__(self) -> int:
        return len(self._items)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Registry {self.kind}: {len(self._items)} entries>"
