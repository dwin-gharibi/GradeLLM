from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable
from uuid import UUID, uuid5

import httpx
import structlog

from gradellm.core.exceptions import TransientError
from gradellm.core.registry import Registry

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class FetchedSubmission:
    external_ref: str
    files: list
    learner_name: str = ""
    learner_email: str = ""
    external_learner_id: str = ""
    assignment_ref: str = ""
    submitted_at: object | None = None
    metadata: dict = field(default_factory=dict)


def fetch_attachment(request: Callable[..., httpx.Response], *args, **kwargs) -> httpx.Response:
    try:
        response = request(*args, **kwargs)
    except (httpx.HTTPError, httpx.InvalidURL):
        raise TransientError("Could not download a submission attachment.") from None
    if response.status_code != 200:
        raise TransientError(f"Attachment download failed (HTTP {response.status_code}).")
    return response


def assignment_targets(tenant, targets) -> dict:
    from django.db.models import Q

    from gradellm.submissions.models import Assignment

    names = {target.strip() for target in targets if isinstance(target, str) and target.strip()}
    ids = {}
    for name in names:
        try:
            ids[name] = UUID(name)
        except ValueError:
            continue
    assignments = Assignment.objects.filter(tenant=tenant).filter(
        Q(slug__in=names) | Q(pk__in=ids.values())
    )
    by_id = {item.pk: item for item in assignments}
    resolved = {name: by_id[pk] for name, pk in ids.items() if pk in by_id}
    resolved.update({item.slug: item for item in assignments})
    return resolved


@dataclass(slots=True)
class DeliveryResult:
    delivered: bool
    detail: str = ""
    external_id: str = ""


def submission_delivery_id(connection, event: str, payload: dict) -> UUID | None:
    if (
        event == "submission.received"
        and payload.get("submission_id")
        and payload.get("attempt")
    ):
        return uuid5(connection.pk, f"{event}:{payload['submission_id']}:{payload['attempt']}")
    return None


@runtime_checkable
class SourceConnector(Protocol):
    name: str

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]: ...


@runtime_checkable
class SinkConnector(Protocol):
    name: str

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult: ...


class BaseConnector:
    name: str = ""
    version: str = "0.1.0"
    title: str = ""
    is_source: bool = False
    is_sink: bool = False
    events: tuple[str, ...] = ()
    required_config: tuple[str, ...] = ()
    secret_config: tuple[str, ...] = ()
    required_credentials: tuple[str, ...] = ()
    supports_webhook: bool = False

    def validate_config(self, config: dict) -> list[str]:
        return [
            key
            for key in self.required_config
            if not config.get(key) or not str(config[key]).strip()
        ]

    def validate_connection(self, config: dict, credentials: dict) -> list[str]:
        settings = {
            **config,
            **{k: v for k, v in credentials.items() if k in self.secret_config},
        }
        missing = self.validate_config(settings)
        for key in self.setup_fields():
            if key not in missing and (not settings.get(key) or not str(settings[key]).strip()):
                missing.append(key)
        for key in self.required_credentials:
            value = credentials.get(key)
            if key not in missing and (not isinstance(value, str) or not value.strip()):
                missing.append(key)
        return missing

    def describe(self) -> dict:
        return {
            "name": self.name,
            "title": self.title or self.name,
            "version": self.version,
            "is_source": self.is_source,
            "is_sink": self.is_sink,
            "events": list(self.events),
            "required_config": self.setup_fields(),
            "supports_webhook": self.supports_webhook,
        }

    def setup_fields(self) -> list[str]:
        fields = list(self.required_config)
        if self.name in {"canvas", "moodle"} and "assignment_id" not in fields:
            fields.append("assignment_id")
        return fields

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        raise NotImplementedError(f"{self.name} is not a source connector")

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        raise NotImplementedError(f"{self.name} is not a sink connector")

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        raise NotImplementedError(f"{self.name} does not accept webhooks")


def scrub(text: str, connection) -> str:
    if not text:
        return text

    connector = connector_registry.try_get(getattr(connection, "connector", ""))
    secret_keys = set(connector.secret_config) if connector else set()
    values = [
        *(getattr(connection, "credentials", None) or {}).values(),
        *(
            value
            for key, value in (getattr(connection, "config", None) or {}).items()
            if key in secret_keys
        ),
    ]

    scrubbed = text
    for secret in sorted({str(v) for v in values if v}, key=len, reverse=True):
        if len(secret) >= 8:
            scrubbed = scrubbed.replace(secret, "[redacted]")
    return scrubbed


connector_registry: Registry[BaseConnector] = Registry("connector")


def register_connector(cls: type[BaseConnector]) -> type[BaseConnector]:
    instance = cls()
    connector_registry.register(
        instance.name,
        instance,
        version=instance.version,
        is_source=instance.is_source,
        is_sink=instance.is_sink,
    )
    return cls
