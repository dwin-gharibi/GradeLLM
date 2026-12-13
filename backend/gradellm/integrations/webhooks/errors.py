from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WebhookRejection(Exception):
    code: str
    message: str
    http_status: int = 400
    retry_after: int | None = None

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"

    def body(self) -> dict:
        payload = {
            "accepted": False,
            "error": {"code": self.code, "message": self.message},
        }
        if self.retry_after is not None:
            payload["error"]["retry_after"] = self.retry_after
        return payload


UNKNOWN_CONNECTION = "unknown_connection"
CONNECTION_INACTIVE = "connection_inactive"
UNSUPPORTED_CONNECTOR = "unsupported_connector"
INVALID_SIGNATURE = "invalid_signature"
MISSING_SIGNATURE = "missing_signature"
STALE_TIMESTAMP = "stale_timestamp"
NO_SECRET_CONFIGURED = "no_secret_configured"
RATE_LIMITED = "rate_limited"
PAYLOAD_TOO_LARGE = "payload_too_large"
HANDLER_FAILED = "handler_failed"
MALFORMED_PAYLOAD = "malformed_payload"


__all__ = [
    "CONNECTION_INACTIVE",
    "HANDLER_FAILED",
    "INVALID_SIGNATURE",
    "MISSING_SIGNATURE",
    "NO_SECRET_CONFIGURED",
    "PAYLOAD_TOO_LARGE",
    "RATE_LIMITED",
    "STALE_TIMESTAMP",
    "UNKNOWN_CONNECTION",
    "UNSUPPORTED_CONNECTOR",
    "WebhookRejection",
]
