from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import structlog

from gradellm.integrations import egress
from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    connector_registry,
)

logger = structlog.get_logger(__name__)

HTTP_TIMEOUT = httpx.Timeout(30.0, connect=10.0)

NOTIFY_EVENTS = (
    "run.completed",
    "run.needs_review",
    "grade.released",
    "submission.received",
)


def headline(event: str, payload: dict) -> str:
    points = payload.get("points")
    maximum = payload.get("max_points")
    score = (
        f"{points:.1f}/{maximum:.0f}" if points is not None and maximum is not None else None
    )
    if event == "grade.released":
        letter = payload.get("letter", "")
        suffix = f" ({letter})" if letter else ""
        return f"Grade released: {score}{suffix}" if score else ("Grade released")
    if event == "run.needs_review":
        confidence = payload.get("confidence", 0)
        return (
            f"Needs review: {points:.1f} points at {confidence:.0%} confidence"
            if points is not None
            else "Needs review"
        )
    if event == "run.completed":
        return f"Graded: {score}" if score else "Run completed"
    if event == "submission.received":
        return f"Submission received from {payload.get('learner', 'a learner')}"
    return event


def detail_lines(payload: dict, limit: int = 6) -> list[str]:
    return [
        f"{key}: {str(value)[:160]}"
        for key, value in list(payload.items())[:limit]
        if not isinstance(value, list | dict)
    ]


def _fail(detail: str) -> DeliveryResult:
    return DeliveryResult(delivered=False, detail=detail[:500])


def _send(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: Any = None,
    data: dict | None = None,
    receipt: tuple[str, int] | None = None,
) -> DeliveryResult:
    try:
        transport, pinned = egress.client(url, timeout=HTTP_TIMEOUT, headers=headers)
    except egress.EgressRefused as exc:
        return _fail(f"refused: {exc}")

    try:
        with transport as client:
            response = client.request(method, pinned, json=json_body, data=data)
    except httpx.HTTPError as exc:
        return _fail(f"{type(exc).__name__}: delivery failed")

    if not 200 <= response.status_code < 300:
        return _fail(f"HTTP {response.status_code}")
    if receipt:
        key, expected = receipt
        try:
            body = response.json()
        except ValueError:
            return _fail("Missing JSON delivery receipt")
        if not isinstance(body, dict) or str(body.get(key)) != str(expected):
            return _fail(f"Delivery not confirmed by provider ({key})")
    return DeliveryResult(delivered=True, detail=f"HTTP {response.status_code}")


@dataclass(frozen=True)
class WebhookSink:
    name: str
    title: str
    body: Callable[[str, dict], Any]
    url_key: str = "webhook_url"
    headers: dict[str, str] = field(default_factory=dict)
    events: tuple[str, ...] = NOTIFY_EVENTS
    receipt: tuple[str, int] | None = None


def _webhook_connector(spec: WebhookSink) -> type[BaseConnector]:
    class _Sink(BaseConnector):
        name = spec.name
        title = spec.title
        is_sink = True
        events = spec.events
        required_config = (spec.url_key,)
        secret_config = (spec.url_key,)

        def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
            url = (connection.credentials or {}).get(spec.url_key) or (
                connection.config or {}
            ).get(spec.url_key, "")
            if not url:
                return _fail(f"no {spec.url_key} configured")
            try:
                body = spec.body(event, payload)
            except Exception as exc:
                return _fail(f"{type(exc).__name__}: delivery failed")
            return _send(
                "POST",
                url,
                headers={"Content-Type": "application/json", **spec.headers},
                json_body=body,
                receipt=spec.receipt,
            )

    _Sink.__name__ = f"{spec.name.title().replace('_', '')}Sink"
    _Sink.__qualname__ = _Sink.__name__
    return _Sink


@dataclass(frozen=True)
class ApiSink:
    name: str
    title: str
    endpoint: Callable[[Any], str]
    body: Callable[[str, dict, Any], Any]
    auth: Callable[[Any], dict[str, str]]
    required_config: tuple[str, ...] = ()
    secret_config: tuple[str, ...] = ()
    method: str = "POST"
    events: tuple[str, ...] = NOTIFY_EVENTS
    receipt: tuple[str, int] | None = None


def _api_connector(spec: ApiSink) -> type[BaseConnector]:
    class _Sink(BaseConnector):
        name = spec.name
        title = spec.title
        is_sink = True
        events = spec.events
        required_config = spec.required_config
        secret_config = spec.secret_config
        required_credentials = spec.secret_config

        def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
            missing = [
                key for key in spec.secret_config if not (connection.credentials or {}).get(key)
            ]
            if missing:
                return _fail(f"missing credential(s): {', '.join(missing)}")
            try:
                url = spec.endpoint(connection)
                headers = {"Content-Type": "application/json", **spec.auth(connection)}
                body = spec.body(event, payload, connection)
            except KeyError as exc:
                return _fail(f"missing config: {exc}")
            except Exception as exc:
                return _fail(f"{type(exc).__name__}: delivery failed")
            return _send(
                spec.method, url, headers=headers, json_body=body, receipt=spec.receipt
            )

    _Sink.__name__ = f"{spec.name.title().replace('_', '')}Sink"
    _Sink.__qualname__ = _Sink.__name__
    return _Sink


@dataclass(frozen=True)
class FormSink:
    name: str
    title: str
    endpoint: Callable[[Any], str]
    form: Callable[[str, dict, Any], dict]
    auth: Callable[[Any], dict[str, str]] = lambda connection: {}
    required_config: tuple[str, ...] = ()
    secret_config: tuple[str, ...] = ()
    events: tuple[str, ...] = NOTIFY_EVENTS
    receipt: tuple[str, int] | None = None


def _form_connector(spec: FormSink) -> type[BaseConnector]:
    class _Sink(BaseConnector):
        name = spec.name
        title = spec.title
        is_sink = True
        events = spec.events
        required_config = spec.required_config
        secret_config = spec.secret_config
        required_credentials = spec.secret_config

        def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
            missing = [
                key for key in spec.secret_config if not (connection.credentials or {}).get(key)
            ]
            if missing:
                return _fail(f"missing credential(s): {', '.join(missing)}")
            try:
                url = spec.endpoint(connection)
                headers = {
                    "Content-Type": "application/x-www-form-urlencoded",
                    **spec.auth(connection),
                }
                form = spec.form(event, payload, connection)
            except KeyError as exc:
                return _fail(f"missing config: {exc}")
            except Exception as exc:
                return _fail(f"{type(exc).__name__}: delivery failed")
            return _send("POST", url, headers=headers, data=form, receipt=spec.receipt)

    _Sink.__name__ = f"{spec.name.title().replace('_', '')}Sink"
    _Sink.__qualname__ = _Sink.__name__
    return _Sink


Spec = WebhookSink | ApiSink | FormSink

_BUILDERS: dict[type, Callable[[Any], type[BaseConnector]]] = {
    WebhookSink: _webhook_connector,
    ApiSink: _api_connector,
    FormSink: _form_connector,
}


def install(specs: list[Spec]) -> list[str]:
    installed: list[str] = []
    for spec in specs:
        if spec.name in connector_registry:
            logger.debug("connector.catalogue_skipped", connector=spec.name)
            continue
        connector = _BUILDERS[type(spec)](spec)()
        connector_registry.register(
            connector.name,
            connector,
            version=connector.version,
            is_source=connector.is_source,
            is_sink=connector.is_sink,
        )
        installed.append(spec.name)
    return installed


__all__ = [
    "NOTIFY_EVENTS",
    "ApiSink",
    "FormSink",
    "WebhookSink",
    "detail_lines",
    "headline",
    "install",
]
