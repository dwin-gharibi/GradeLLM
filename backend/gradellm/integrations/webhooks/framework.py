from __future__ import annotations

import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta

import structlog
from django.db import IntegrityError, transaction
from django.utils.datastructures import CaseInsensitiveMapping

from gradellm.integrations.base import connector_registry, scrub
from gradellm.integrations.models import Connection, SyncLog
from gradellm.integrations.webhooks import errors, ratelimit, signatures
from gradellm.integrations.webhooks.models import WebhookDelivery

logger = structlog.get_logger(__name__)

MAX_BODY_BYTES = 5 * 1024 * 1024

EVENT_HEADERS = (
    "x-github-event",
    "x-gitlab-event",
    "x-event-key",
    "webhook-event",
    "x-gradellm-event",
)

FAILURE_THRESHOLD = 3
FAILURE_WINDOW_MINUTES = 15


@dataclass(slots=True)
class Result:
    http_status: int
    body: dict
    headers: dict[str, str] = field(default_factory=dict)
    ingested: int = 0
    delivery: WebhookDelivery | None = None


def scheme_for(connector) -> str:
    return getattr(connector, "webhook_scheme", "connector")


def secret_for(connection, connector) -> str:
    key = getattr(connector, "webhook_secret_key", "webhook_secret")
    credentials = connection.credentials or {}
    return str(credentials.get(key) or (connection.config or {}).get(key) or "")


def event_name(headers: Mapping[str, str], body: bytes) -> str:
    normalised = signatures.lower_headers(headers)
    for name in EVENT_HEADERS:
        value = normalised.get(name)
        if value:
            return str(value)[:96]
    try:
        payload = json.loads(body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return ""
    if isinstance(payload, dict) and "update_id" in payload:
        for key in ("message", "edited_message", "channel_post", "callback_query"):
            if key in payload:
                return key
    return ""


def receive(
    connection_id, *, headers: Mapping[str, str], body: bytes, remote_addr: str = ""
) -> Result:
    started = time.perf_counter()

    connection = (
        Connection.objects.filter(id=connection_id, tenant__is_active=True)
        .select_related("tenant")
        .first()
    )
    if connection is None:
        return _refusal(
            None,
            errors.WebhookRejection(
                errors.UNKNOWN_CONNECTION, "No such webhook endpoint.", http_status=404
            ),
        )
    if not connection.is_active:
        return _refusal(
            connection,
            errors.WebhookRejection(
                errors.CONNECTION_INACTIVE,
                "This webhook endpoint has been deactivated.",
                http_status=404,
            ),
            body=body,
            headers=headers,
        )

    connector = connector_registry.try_get(connection.connector)
    if connector is None or not connector.supports_webhook:
        return _refusal(
            connection,
            errors.WebhookRejection(
                errors.UNSUPPORTED_CONNECTOR,
                f"The {connection.connector} connector does not accept webhooks.",
            ),
            body=body,
            headers=headers,
        )

    if len(body) > MAX_BODY_BYTES:
        return _refusal(
            connection,
            errors.WebhookRejection(
                errors.PAYLOAD_TOO_LARGE,
                f"Body exceeds the {MAX_BODY_BYTES} byte limit.",
                http_status=413,
            ),
            body=b"",
            headers=headers,
            connector_name=connection.connector,
        )

    allowance = ratelimit.check(connection)
    if not allowance.allowed:
        return _refusal(
            connection,
            errors.WebhookRejection(
                errors.RATE_LIMITED,
                f"More than {allowance.limit} deliveries in one minute.",
                http_status=429,
                retry_after=allowance.retry_after,
            ),
            body=body,
            headers=headers,
            status=WebhookDelivery.Status.RATE_LIMITED,
            extra_headers={
                "Retry-After": str(allowance.retry_after),
                "X-RateLimit-Limit": str(allowance.limit),
                "X-RateLimit-Remaining": "0",
            },
        )

    scheme = scheme_for(connector)
    verification = signatures.verify(
        scheme,
        secret=secret_for(connection, connector),
        headers=headers,
        body=body,
        header=getattr(connector, "webhook_signature_header", ""),
        tolerance=int((connection.config or {}).get("webhook_tolerance_s", 300)),
    )
    if not verification.valid:
        rejection = _signature_rejection(verification)
        return _refusal(connection, rejection, body=body, headers=headers, scheme=scheme)

    key = signatures.idempotency_key(headers, body)
    try:
        with transaction.atomic():
            delivery = WebhookDelivery.objects.create(
                tenant=connection.tenant,
                connection=connection,
                connector=connection.connector,
                idempotency_key=key,
                event=event_name(headers, body),
                status=WebhookDelivery.Status.PROCESSING,
                signature_scheme=scheme,
                body_bytes=len(body),
                body_sha256=signatures.body_digest(body),
            )
    except IntegrityError:
        logger.info("webhook.duplicate", connection=str(connection.id), idempotency_key=key)
        duplicate = WebhookDelivery.objects.create(
            tenant=connection.tenant,
            connection=connection,
            connector=connection.connector,
            idempotency_key=key,
            event=event_name(headers, body),
            status=WebhookDelivery.Status.DUPLICATE,
            reason_code="duplicate",
            reason="Already delivered.",
            signature_scheme=scheme,
            body_bytes=len(body),
            body_sha256=signatures.body_digest(body),
            duration_ms=_elapsed(started),
        )
        return Result(
            http_status=200,
            body={"accepted": True, "duplicate": True, "ingested": 0},
            delivery=duplicate,
        )

    try:
        fetched = connector.handle_webhook(
            connection, headers=CaseInsensitiveMapping(headers), body=body
        )
        ingested = _ingest(connection, fetched)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        detail = f"{type(exc).__name__}: {exc}"
        WebhookDelivery.objects.filter(pk=delivery.pk).update(
            status=WebhookDelivery.Status.REJECTED,
            reason_code=errors.MALFORMED_PAYLOAD,
            reason=detail[:255],
            http_status=400,
            duration_ms=_elapsed(started),
        )
        logger.warning(
            "webhook.malformed_payload",
            connector=connection.connector,
            connection=str(connection.id),
        )
        return Result(
            http_status=400,
            body=errors.WebhookRejection(
                errors.MALFORMED_PAYLOAD, "The request body could not be parsed."
            ).body(),
            delivery=delivery,
        )
    except Exception as exc:
        logger.warning(
            "webhook.handler_failed",
            error_type=type(exc).__name__,
            connector=connection.connector,
            connection=str(connection.id),
        )
        detail = scrub(f"{type(exc).__name__}: {exc}", connection)
        WebhookDelivery.objects.filter(pk=delivery.pk).update(
            status=WebhookDelivery.Status.FAILED,
            reason_code=errors.HANDLER_FAILED,
            reason=detail[:255],
            http_status=500,
            duration_ms=_elapsed(started),
        )
        SyncLog.objects.create(
            tenant=connection.tenant,
            connection=connection,
            direction="inbound",
            succeeded=False,
            detail=detail[:2000],
            duration_ms=_elapsed(started),
        )
        _report_repeated_failures(connection, detail)
        return Result(
            http_status=500,
            body=errors.WebhookRejection(
                errors.HANDLER_FAILED, "The delivery could not be processed."
            ).body(),
            delivery=delivery,
        )

    WebhookDelivery.objects.filter(pk=delivery.pk).update(
        status=WebhookDelivery.Status.ACCEPTED,
        http_status=200,
        ingested=ingested,
        duration_ms=_elapsed(started),
    )
    SyncLog.objects.create(
        tenant=connection.tenant,
        connection=connection,
        direction="inbound",
        succeeded=True,
        items=ingested,
        duration_ms=_elapsed(started),
    )
    delivery.refresh_from_db()
    return Result(
        http_status=200,
        body={"accepted": True, "duplicate": False, "ingested": ingested},
        headers={"X-RateLimit-Remaining": str(allowance.remaining)},
        ingested=ingested,
        delivery=delivery,
    )


def _report_repeated_failures(connection, detail: str) -> None:
    from django.utils import timezone

    since = timezone.now() - timedelta(minutes=FAILURE_WINDOW_MINUTES)
    failures = WebhookDelivery.objects.filter(
        connection=connection,
        status=WebhookDelivery.Status.FAILED,
        created_at__gte=since,
    ).count()
    if failures < FAILURE_THRESHOLD:
        return

    from gradellm.notifications import emitters

    emitters.webhook_failing(
        connection,
        failures=failures,
        window_minutes=FAILURE_WINDOW_MINUTES,
        reason=detail[:200],
    )


def _ingest(connection, fetched) -> int:
    if not fetched:
        return 0
    from gradellm.integrations.tasks import ingest_fetched

    return len(ingest_fetched(connection, fetched))


def _signature_rejection(verification: signatures.Verification) -> errors.WebhookRejection:
    reason = verification.reason
    if "outside" in reason:
        return errors.WebhookRejection(errors.STALE_TIMESTAMP, reason, http_status=401)
    if "no secret is configured" in reason:
        return errors.WebhookRejection(errors.NO_SECRET_CONFIGURED, reason, http_status=500)
    if reason.startswith("missing"):
        return errors.WebhookRejection(errors.MISSING_SIGNATURE, reason, http_status=401)
    return errors.WebhookRejection(
        errors.INVALID_SIGNATURE, reason or "Signature verification failed.", http_status=401
    )


def _refusal(
    connection,
    rejection: errors.WebhookRejection,
    *,
    body: bytes = b"",
    headers: Mapping[str, str] | None = None,
    scheme: str = "",
    status: str = WebhookDelivery.Status.REJECTED,
    extra_headers: dict[str, str] | None = None,
    connector_name: str = "",
) -> Result:
    delivery = None
    if connection is not None:
        delivery = WebhookDelivery.objects.create(
            tenant=connection.tenant,
            connection=connection,
            connector=connector_name or connection.connector,
            idempotency_key=signatures.idempotency_key(headers or {}, body),
            event=event_name(headers or {}, body),
            status=status,
            reason_code=rejection.code,
            reason=rejection.message[:255],
            http_status=rejection.http_status,
            signature_scheme=scheme,
            body_bytes=len(body),
            body_sha256=signatures.body_digest(body) if body else "",
        )
        logger.warning(
            "webhook.refused",
            connection=str(connection.id),
            connector=connection.connector,
            code=rejection.code,
        )

    return Result(
        http_status=rejection.http_status,
        body=rejection.body(),
        headers=extra_headers or {},
        delivery=delivery,
    )


def _elapsed(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)


__all__ = ["EVENT_HEADERS", "MAX_BODY_BYTES", "Result", "receive", "scheme_for", "secret_for"]
