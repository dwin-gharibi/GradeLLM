"""Isolated student regrade request storage, validation, rate limiting, and API view.

Stores requests in a separate append-only JSONL file (configured via
``GRADELLM_REGRADE_STORE_PATH``) so primary grading records and database schemas
remain completely untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MIN_REASON_LENGTH = 10
MAX_REASON_LENGTH = 2000
DEFAULT_RATE_LIMIT = 5
DEFAULT_WINDOW_SECONDS = 3600


def regrade_requests_enabled() -> bool:
    raw = os.environ.get("GRADELLM_ENABLE_REGRADE_REQUESTS", "1")
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def hash_participant_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def default_store_path() -> Path:
    configured = os.environ.get("GRADELLM_REGRADE_STORE_PATH")
    if configured:
        return Path(configured)
    return Path(tempfile.gettempdir()) / "gradellm_regrade_requests.jsonl"


@dataclass(slots=True)
class RegradeRequestRecord:
    id: str
    participant_token_hash: str
    submission_id: str
    reason: str
    criterion_key: str | None = None
    status: str = "pending"
    created_at: str = ""

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "submission_id": self.submission_id,
            "criterion_key": self.criterion_key,
            "reason": self.reason,
            "status": self.status,
            "created_at": self.created_at,
        }


class ValidationError(ValueError):
    """Raised when a regrade request payload fails validation."""


class RateLimitExceeded(Exception):
    """Raised when a participant exceeds the allowed regrade submission rate."""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by hashed token."""

    def __init__(self, max_requests: int = DEFAULT_RATE_LIMIT, window_seconds: int = DEFAULT_WINDOW_SECONDS):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str, *, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                raise RateLimitExceeded(
                    f"Rate limit exceeded: max {self.max_requests} regrade requests per {self.window_seconds}s."
                )
            bucket.append(current)


def validate_regrade_payload(payload: dict[str, Any]) -> tuple[str, str | None, str]:
    submission_id = str(payload.get("submission_id") or "").strip()
    if not submission_id or len(submission_id) > 128:
        raise ValidationError("submission_id is required and must be at most 128 characters.")

    criterion_key_raw = payload.get("criterion_key")
    criterion_key = str(criterion_key_raw).strip() if criterion_key_raw else None
    if criterion_key and len(criterion_key) > 128:
        raise ValidationError("criterion_key must be at most 128 characters.")

    reason = str(payload.get("reason") or "").strip()
    if len(reason) < MIN_REASON_LENGTH:
        raise ValidationError(f"reason must be at least {MIN_REASON_LENGTH} characters.")
    if len(reason) > MAX_REASON_LENGTH:
        raise ValidationError(f"reason must be at most {MAX_REASON_LENGTH} characters.")

    return submission_id, criterion_key, reason


class RegradeRequestStore:
    """Append-only JSONL store isolated from primary grading database tables."""

    def __init__(self, path: Path | None = None):
        self.path = path or default_store_path()
        self._lock = threading.Lock()

    def create(
        self,
        *,
        participant_token: str,
        submission_id: str,
        reason: str,
        criterion_key: str | None = None,
    ) -> RegradeRequestRecord:
        record = RegradeRequestRecord(
            id=str(uuid.uuid4()),
            participant_token_hash=hash_participant_token(participant_token),
            submission_id=submission_id,
            criterion_key=criterion_key,
            reason=reason,
            status="pending",
            created_at=datetime.now(timezone.utc).isoformat(),
        )
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
        return record

    def list_for_token(self, participant_token: str) -> list[RegradeRequestRecord]:
        token_hash = hash_participant_token(participant_token)
        if not self.path.is_file():
            return []
        records: list[RegradeRequestRecord] = []
        with self._lock:
            with self.path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("participant_token_hash") == token_hash:
                        records.append(RegradeRequestRecord(**data))
        return records


_default_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.environ.get("GRADELLM_REGRADE_RATE_LIMIT", DEFAULT_RATE_LIMIT)),
    window_seconds=int(os.environ.get("GRADELLM_REGRADE_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS)),
)


def submit_regrade_request(
    *,
    participant_token: str,
    payload: dict[str, Any],
    store: RegradeRequestStore | None = None,
    limiter: SlidingWindowRateLimiter | None = None,
) -> RegradeRequestRecord:
    """Validate, rate-limit, and persist a student regrade request."""
    if not regrade_requests_enabled():
        raise PermissionError("Regrade requests are currently disabled.")
    if not participant_token or not participant_token.strip():
        raise ValidationError("A valid participant token is required.")

    submission_id, criterion_key, reason = validate_regrade_payload(payload)
    active_limiter = limiter or _default_limiter
    active_limiter.check_and_record(hash_participant_token(participant_token))

    active_store = store or RegradeRequestStore()
    return active_store.create(
        participant_token=participant_token,
        submission_id=submission_id,
        criterion_key=criterion_key,
        reason=reason,
    )


try:
    from rest_framework import status
    from rest_framework.permissions import AllowAny
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class RegradeRequestView(APIView):
        """Student-facing endpoint to list and submit regrade requests."""

        permission_classes = [AllowAny]

        def get(self, request, token: str):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            store = RegradeRequestStore()
            items = [r.to_public_dict() for r in store.list_for_token(token)]
            return Response({"results": items}, status=status.HTTP_200_OK)

        def post(self, request, token: str):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            try:
                record = submit_regrade_request(
                    participant_token=token,
                    payload=request.data if isinstance(request.data, dict) else {},
                )
            except ValidationError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            except RateLimitExceeded as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            return Response(record.to_public_dict(), status=status.HTTP_201_CREATED)

except Exception:  # pragma: no cover - allows standalone unit testing without Django/DRF settings
    RegradeRequestView = None  # type: ignore[assignment]
