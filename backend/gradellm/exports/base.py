from __future__ import annotations

from dataclasses import dataclass, field

from gradellm.core.registry import Registry


class ExportScope:
    RUN = "run"
    COHORT = "cohort"
    EVIDENCE = "evidence"
    PACKAGE = "package"

    ALL = (RUN, COHORT, EVIDENCE, PACKAGE)


@dataclass(slots=True)
class ExportResult:
    filename: str
    media_type: str
    data: bytes
    metadata: dict = field(default_factory=dict)

    @property
    def size_bytes(self) -> int:
        return len(self.data)


class BaseExporter:
    name: str = ""
    version: str = "0.1.0"
    title: str = ""
    scope: str = ExportScope.RUN
    extension: str = "txt"
    media_type: str = "application/octet-stream"
    inline: bool = False

    def describe(self) -> dict:
        return {
            "name": self.name,
            "title": self.title or self.name,
            "version": self.version,
            "scope": self.scope,
            "extension": self.extension,
            "media_type": self.media_type,
        }

    def filename_for(self, snapshot: dict) -> str:
        stem = snapshot.get("filename_stem") or self.scope
        return f"{stem}.{self.extension}"

    def render(self, snapshot: dict) -> bytes:
        raise NotImplementedError(f"exporter {self.name!r} does not implement render()")

    def export(self, snapshot: dict) -> ExportResult:
        if snapshot.get("scope") != self.scope:
            raise ValueError(
                f"exporter {self.name!r} needs a {self.scope!r} snapshot, "
                f"got {snapshot.get('scope')!r}"
            )
        data = self.render(snapshot)
        return ExportResult(
            filename=self.filename_for(snapshot),
            media_type=self.media_type,
            data=data,
            metadata={
                "exporter": self.name,
                "version": self.version,
                "redacted": bool(snapshot.get("redacted")),
            },
        )


exporter_registry: Registry[BaseExporter] = Registry("exporter")


def register_exporter(cls: type[BaseExporter]) -> type[BaseExporter]:
    instance = cls()
    exporter_registry.register(
        instance.name,
        instance,
        version=instance.version,
        scope=instance.scope,
        extension=instance.extension,
    )
    return cls


def exporters_for(scope: str) -> list[BaseExporter]:
    return sorted(
        (item for item in exporter_registry.all() if item.scope == scope),
        key=lambda item: item.name,
    )
