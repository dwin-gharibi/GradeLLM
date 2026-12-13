from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import time
from collections.abc import Mapping
from dataclasses import dataclass

import structlog

logger = structlog.get_logger(__name__)

DEFAULT_TOLERANCE_S = 300

ID_HEADERS = (
    "webhook-id",
    "x-github-delivery",
    "x-gitlab-event-uuid",
    "x-request-id",
    "x-gradellm-delivery",
    "idempotency-key",
)


@dataclass(frozen=True, slots=True)
class Verification:
    valid: bool
    scheme: str = ""
    reason: str = ""
    timestamp: int | None = None


def lower_headers(headers: Mapping[str, str]) -> dict[str, str]:
    return {str(key).lower(): value for key, value in headers.items()}


def _hex_hmac(secret: bytes, payload: bytes) -> str:
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()


def _matches(expected: str, provided: str) -> bool:
    return hmac.compare_digest(expected, provided)


def _check_timestamp(raw: str, tolerance: int) -> tuple[bool, int | None, str]:
    try:
        timestamp = int(float(raw))
    except (TypeError, ValueError):
        return False, None, "timestamp is not a number"
    if abs(time.time() - timestamp) > tolerance:
        return False, timestamp, f"timestamp is outside the {tolerance}s window"
    return True, timestamp, ""


def verify_shared_secret(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    provided = headers.get(header.lower(), "")
    if not provided:
        return Verification(False, "shared_secret", f"missing {header}")
    if not _matches(secret, provided):
        return Verification(False, "shared_secret", "secret does not match")
    return Verification(True, "shared_secret")


def verify_github(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    provided = headers.get(header.lower() or "x-hub-signature-256", "")
    if not provided:
        return Verification(False, "github", "missing X-Hub-Signature-256")
    expected = "sha256=" + _hex_hmac(secret.encode(), body)
    if not _matches(expected, provided):
        return Verification(False, "github", "signature does not match")
    return Verification(True, "github")


def verify_slack(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    provided = headers.get(header.lower() or "x-slack-signature", "")
    raw_timestamp = headers.get("x-slack-request-timestamp", "")
    if not provided or not raw_timestamp:
        return Verification(False, "slack", "missing signature or timestamp header")

    fresh, timestamp, reason = _check_timestamp(raw_timestamp, tolerance)
    if not fresh:
        return Verification(False, "slack", reason, timestamp)

    base = b"v0:" + raw_timestamp.encode() + b":" + body
    expected = "v0=" + _hex_hmac(secret.encode(), base)
    if not _matches(expected, provided):
        return Verification(False, "slack", "signature does not match", timestamp)
    return Verification(True, "slack", timestamp=timestamp)


def verify_standard_webhooks(
    secret, headers, body, *, header: str, tolerance: int
) -> Verification:
    message_id = headers.get("webhook-id", "")
    raw_timestamp = headers.get("webhook-timestamp", "")
    provided = headers.get(header.lower() or "webhook-signature", "")
    if not (message_id and raw_timestamp and provided):
        return Verification(False, "standard_webhooks", "missing webhook-* headers")

    fresh, timestamp, reason = _check_timestamp(raw_timestamp, tolerance)
    if not fresh:
        return Verification(False, "standard_webhooks", reason, timestamp)

    material = secret[len("whsec_") :] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(material, validate=True)
    except (binascii.Error, ValueError):
        key = material.encode()

    base = f"{message_id}.{raw_timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, base, hashlib.sha256).digest()).decode()
    for candidate in provided.split(" "):
        version, _, value = candidate.partition(",")
        if version == "v1" and _matches(expected, value):
            return Verification(True, "standard_webhooks", timestamp=timestamp)
    return Verification(False, "standard_webhooks", "no signature matched", timestamp)


def verify_hmac_sha256(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    name = (header or "x-gradellm-signature").lower()
    provided = headers.get(name, "")
    if not provided:
        return Verification(False, "hmac_sha256", f"missing {name}")

    raw_timestamp = headers.get("x-gradellm-timestamp", "") or headers.get("x-timestamp", "")
    timestamp = None
    payload = body
    if raw_timestamp:
        fresh, timestamp, reason = _check_timestamp(raw_timestamp, tolerance)
        if not fresh:
            return Verification(False, "hmac_sha256", reason, timestamp)
        payload = raw_timestamp.encode() + b"." + body

    expected = _hex_hmac(secret.encode(), payload)
    candidate = provided.split("=", 1)[1] if provided.startswith("sha256=") else provided
    if not _matches(expected, candidate):
        return Verification(False, "hmac_sha256", "signature does not match", timestamp)
    return Verification(True, "hmac_sha256", timestamp=timestamp)


def verify_none(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    return Verification(True, "none", "no verification configured")


def verify_connector(secret, headers, body, *, header: str, tolerance: int) -> Verification:
    return Verification(True, "connector", "verified by the connector itself")


SCHEMES = {
    "connector": verify_connector,
    "github": verify_github,
    "hmac_sha256": verify_hmac_sha256,
    "none": verify_none,
    "shared_secret": verify_shared_secret,
    "slack": verify_slack,
    "standard_webhooks": verify_standard_webhooks,
}


def verify(
    scheme: str,
    *,
    secret: str,
    headers: Mapping[str, str],
    body: bytes,
    header: str = "",
    tolerance: int = DEFAULT_TOLERANCE_S,
) -> Verification:
    verifier = SCHEMES.get(scheme)
    if verifier is None:
        logger.warning("webhook.unknown_scheme", scheme=scheme)
        return Verification(False, scheme, f"unknown signature scheme {scheme!r}")
    if verifier not in (verify_none, verify_connector) and not secret:
        return Verification(False, scheme, "no secret is configured for this connection")
    return verifier(secret, lower_headers(headers), body, header=header, tolerance=tolerance)


def idempotency_key(headers: Mapping[str, str], body: bytes) -> str:
    normalised = lower_headers(headers)
    for name in ID_HEADERS:
        value = normalised.get(name)
        if value:
            return f"{name}:{value}"[:128]
    return "body:" + hashlib.sha256(body).hexdigest()


def body_digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


__all__ = [
    "DEFAULT_TOLERANCE_S",
    "ID_HEADERS",
    "SCHEMES",
    "Verification",
    "body_digest",
    "idempotency_key",
    "lower_headers",
    "verify",
]
