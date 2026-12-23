"""Isolated student regrade request storage, validation, rate limiting, and API views.

Stores requests in a separate append-only JSONL file (configured via
``GRADELLM_REGRADE_STORE_PATH``) so primary grading records and database schemas
remain completely untouched.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from collections import defaultdict, deque
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MIN_REASON_LENGTH = 10
MAX_REASON_LENGTH = 2000
DEFAULT_RATE_LIMIT = 5
DEFAULT_WINDOW_SECONDS = 3600
DEFAULT_MAX_STORE_BYTES = 10 * 1024 * 1024  # 10 MiB
ALLOWED_STATUSES = {"pending", "approved", "rejected"}


def regrade_requests_enabled() -> bool:
    raw = os.environ.get("GRADELLM_ENABLE_REGRADE_REQUESTS", "1")
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def hash_participant_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def default_store_path() -> Path:
    configured = os.environ.get("GRADELLM_REGRADE_STORE_PATH")
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parents[2] / "data" / "regrade_requests.jsonl"


def max_store_bytes() -> int:
    raw = os.environ.get("GRADELLM_REGRADE_MAX_BYTES")
    if raw is None:
        return DEFAULT_MAX_STORE_BYTES
    return max(1024, int(raw))


@dataclass(slots=True)
class RegradeRequestRecord:
    id: str
    participant_token_hash: str
    submission_id: str
    reason: str
    criterion_key: str | None = None
    status: str = "pending"
    created_at: str = ""
    resolution_note: str | None = None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "submission_id": self.submission_id,
            "criterion_key": self.criterion_key,
            "reason": self.reason,
            "status": self.status,
            "created_at": self.created_at,
            "resolution_note": self.resolution_note,
        }


class ValidationError(ValueError):
    """Raised when a regrade request payload fails validation."""


class RateLimitExceeded(Exception):
    """Raised when a participant or client IP exceeds the allowed submission rate."""


class StoreCapacityExceeded(RuntimeError):
    """Raised when the isolated regrade JSONL store reaches its configured size cap."""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by hashed token or IP."""

    def __init__(
        self,
        max_requests: int = DEFAULT_RATE_LIMIT,
        window_seconds: int = DEFAULT_WINDOW_SECONDS,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(self, key: str, *, now: float | None = None) -> None:
        current = time.monotonic() if now is None else now
        cutoff = current - self.window_seconds
        if self._try_django_cache(key):
            return
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                raise RateLimitExceeded(
                    f"Rate limit exceeded: max {self.max_requests} regrade requests per {self.window_seconds}s."
                )
            bucket.append(current)

    def _try_django_cache(self, key: str) -> bool:
        """Use Django's shared cache backend when configured; return False otherwise."""
        try:
            from django.conf import settings
            from django.core.cache import cache

            if not settings.configured:
                return False
            cache_key = f"gradellm:regrade_rl:{key}"
            count = cache.get(cache_key)
            if count is None:
                cache.set(cache_key, 1, timeout=self.window_seconds)
                return True
            if int(count) >= self.max_requests:
                raise RateLimitExceeded(
                    f"Rate limit exceeded: max {self.max_requests} regrade requests per {self.window_seconds}s."
                )
            cache.incr(cache_key)
            return True
        except RateLimitExceeded:
            raise
        except Exception:
            return False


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


def verify_participant_token_if_db_ready(token: str) -> bool:
    """Verify the participant token exists when Django DB is active; return True otherwise."""
    try:
        from django.apps import apps
        from django.conf import settings

        if not settings.configured or not apps.ready:
            return True
        from gradellm.boards.models import ParticipantLink

        return ParticipantLink.objects.filter(token=token, is_active=True).exists()
    except Exception:
        return True


class RegradeRequestStore:
    """Append-only JSONL store isolated from primary grading database tables."""

    def __init__(self, path: Path | None = None, *, max_bytes: int | None = None):
        self.path = path or default_store_path()
        self.max_bytes = max_store_bytes() if max_bytes is None else max_bytes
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
            created_at=datetime.now(UTC).isoformat(),
        )
        encoded = json.dumps(asdict(record), ensure_ascii=False) + "\n"
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            current_size = self.path.stat().st_size if self.path.is_file() else 0
            if current_size + len(encoded.encode("utf-8")) > self.max_bytes:
                raise StoreCapacityExceeded(
                    "Regrade request store has reached its maximum configured size."
                )
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(encoded)
        return record

    def _read_all_unlocked(self) -> list[RegradeRequestRecord]:
        if not self.path.is_file():
            return []
        records: list[RegradeRequestRecord] = []
        with self.path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                records.append(RegradeRequestRecord(**data))
        return records

    def list_all(self, *, status_filter: str | None = None) -> list[RegradeRequestRecord]:
        with self._lock:
            records = self._read_all_unlocked()
        if status_filter:
            records = [r for r in records if r.status == status_filter]
        return records

    def list_for_token(self, participant_token: str) -> list[RegradeRequestRecord]:
        token_hash = hash_participant_token(participant_token)
        with self._lock:
            return [
                r for r in self._read_all_unlocked() if r.participant_token_hash == token_hash
            ]

    def update_status(
        self,
        request_id: str,
        *,
        new_status: str,
        resolution_note: str | None = None,
    ) -> RegradeRequestRecord | None:
        if new_status not in ALLOWED_STATUSES:
            raise ValidationError(
                f"status must be one of: {', '.join(sorted(ALLOWED_STATUSES))}."
            )
        with self._lock:
            records = self._read_all_unlocked()
            updated: RegradeRequestRecord | None = None
            for rec in records:
                if rec.id == request_id:
                    rec.status = new_status
                    rec.resolution_note = (
                        str(resolution_note).strip()[:MAX_REASON_LENGTH]
                        if resolution_note
                        else None
                    )
                    updated = rec
                    break
            if updated is None:
                return None
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("w", encoding="utf-8") as handle:
                for rec in records:
                    handle.write(json.dumps(asdict(rec), ensure_ascii=False) + "\n")
            return updated


_default_limiter = SlidingWindowRateLimiter(
    max_requests=int(os.environ.get("GRADELLM_REGRADE_RATE_LIMIT", DEFAULT_RATE_LIMIT)),
    window_seconds=int(
        os.environ.get("GRADELLM_REGRADE_WINDOW_SECONDS", DEFAULT_WINDOW_SECONDS)
    ),
)


def submit_regrade_request(
    *,
    participant_token: str,
    payload: dict[str, Any],
    store: RegradeRequestStore | None = None,
    limiter: SlidingWindowRateLimiter | None = None,
    client_ip: str | None = None,
) -> RegradeRequestRecord:
    """Validate, rate-limit, and persist a student regrade request."""
    if not regrade_requests_enabled():
        raise PermissionError("Regrade requests are currently disabled.")
    if not participant_token or not participant_token.strip():
        raise ValidationError("A valid participant token is required.")

    submission_id, criterion_key, reason = validate_regrade_payload(payload)
    active_limiter = limiter or _default_limiter
    token_hash = hash_participant_token(participant_token)
    active_limiter.check_and_record(f"tok:{token_hash}")
    if client_ip:
        active_limiter.check_and_record(f"ip:{hash_participant_token(client_ip)}")

    active_store = store or RegradeRequestStore()
    return active_store.create(
        participant_token=participant_token,
        submission_id=submission_id,
        criterion_key=criterion_key,
        reason=reason,
    )


try:
    from django.core.exceptions import ImproperlyConfigured
except ImportError:  # pragma: no cover

    class ImproperlyConfigured(Exception):  # type: ignore[no-redef]
        pass


try:
    from drf_spectacular.utils import OpenApiParameter, extend_schema
    from rest_framework import serializers, status
    from rest_framework.permissions import AllowAny, IsAdminUser
    from rest_framework.response import Response
    from rest_framework.views import APIView

    class RegradeErrorSerializer(serializers.Serializer):
        detail = serializers.CharField()

    class RegradeRequestCreateSerializer(serializers.Serializer):
        submission_id = serializers.CharField(max_length=128)
        criterion_key = serializers.CharField(
            max_length=128, required=False, allow_null=True, allow_blank=True
        )
        reason = serializers.CharField(
            min_length=MIN_REASON_LENGTH, max_length=MAX_REASON_LENGTH
        )

    class RegradeRequestResponseSerializer(serializers.Serializer):
        id = serializers.CharField()
        submission_id = serializers.CharField()
        criterion_key = serializers.CharField(allow_null=True)
        reason = serializers.CharField()
        status = serializers.CharField()
        created_at = serializers.CharField()
        resolution_note = serializers.CharField(allow_null=True)

    class RegradeRequestListResponseSerializer(serializers.Serializer):
        results = RegradeRequestResponseSerializer(many=True)

    class RegradeReviewUpdateSerializer(serializers.Serializer):
        id = serializers.CharField()
        status = serializers.CharField()
        resolution_note = serializers.CharField(
            max_length=MAX_REASON_LENGTH, required=False, allow_null=True, allow_blank=True
        )

    class RegradeRequestView(APIView):
        """Student-facing endpoint to list and submit regrade requests."""

        permission_classes = [AllowAny]

        @extend_schema(
            operation_id="participants_regrades_list",
            tags=["Regrades"],
            summary="List regrade requests for a participant link",
            parameters=[
                OpenApiParameter(
                    name="token",
                    type=str,
                    location=OpenApiParameter.PATH,
                    description="Participant share token.",
                )
            ],
            responses={
                200: RegradeRequestListResponseSerializer,
                404: RegradeErrorSerializer,
                503: RegradeErrorSerializer,
            },
        )
        def get(self, request, token: str):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            if not verify_participant_token_if_db_ready(token):
                return Response(
                    {"detail": "Invalid or expired participant token."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            store = RegradeRequestStore()
            items = [r.to_public_dict() for r in store.list_for_token(token)]
            return Response({"results": items}, status=status.HTTP_200_OK)

        @extend_schema(
            operation_id="participants_regrades_create",
            tags=["Regrades"],
            summary="Submit a regrade request for a participant link",
            parameters=[
                OpenApiParameter(
                    name="token",
                    type=str,
                    location=OpenApiParameter.PATH,
                    description="Participant share token.",
                )
            ],
            request=RegradeRequestCreateSerializer,
            responses={
                201: RegradeRequestResponseSerializer,
                400: RegradeErrorSerializer,
                404: RegradeErrorSerializer,
                429: RegradeErrorSerializer,
                503: RegradeErrorSerializer,
                507: RegradeErrorSerializer,
            },
        )
        def post(self, request, token: str):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            if not verify_participant_token_if_db_ready(token):
                return Response(
                    {"detail": "Invalid or expired participant token."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            client_ip = request.META.get("REMOTE_ADDR")
            try:
                record = submit_regrade_request(
                    participant_token=token,
                    payload=request.data if isinstance(request.data, dict) else {},
                    client_ip=client_ip,
                )
            except ValidationError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            except RateLimitExceeded as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            except StoreCapacityExceeded as exc:
                return Response(
                    {"detail": str(exc)}, status=status.HTTP_507_INSUFFICIENT_STORAGE
                )
            return Response(record.to_public_dict(), status=status.HTTP_201_CREATED)

    class RegradeReviewView(APIView):
        """Staff-only endpoint to list and resolve regrade requests from the isolated store."""

        permission_classes = [IsAdminUser]

        @extend_schema(
            operation_id="regrades_list",
            tags=["Regrades"],
            summary="List all regrade requests (staff only)",
            parameters=[
                OpenApiParameter(
                    name="status",
                    type=str,
                    required=False,
                    enum=sorted(ALLOWED_STATUSES),
                    description="Optional status filter.",
                )
            ],
            responses={
                200: RegradeRequestListResponseSerializer,
                503: RegradeErrorSerializer,
            },
        )
        def get(self, request):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            status_filter = request.query_params.get("status")
            store = RegradeRequestStore()
            items = [r.to_public_dict() for r in store.list_all(status_filter=status_filter)]
            return Response({"results": items}, status=status.HTTP_200_OK)

        @extend_schema(
            operation_id="regrades_update",
            tags=["Regrades"],
            summary="Update a regrade request status (staff only)",
            request=RegradeReviewUpdateSerializer,
            responses={
                200: RegradeRequestResponseSerializer,
                400: RegradeErrorSerializer,
                404: RegradeErrorSerializer,
                503: RegradeErrorSerializer,
            },
        )
        def patch(self, request):
            if not regrade_requests_enabled():
                return Response(
                    {"detail": "Regrade requests are disabled."},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
            data = request.data if isinstance(request.data, dict) else {}
            request_id = str(data.get("id") or "").strip()
            new_status = str(data.get("status") or "").strip()
            if not request_id:
                return Response(
                    {"detail": "id is required."}, status=status.HTTP_400_BAD_REQUEST
                )
            store = RegradeRequestStore()
            try:
                updated = store.update_status(
                    request_id,
                    new_status=new_status,
                    resolution_note=data.get("resolution_note"),
                )
            except ValidationError as exc:
                return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            if updated is None:
                return Response(
                    {"detail": "Regrade request not found."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            return Response(updated.to_public_dict(), status=status.HTTP_200_OK)

except (ImportError, ImproperlyConfigured):  # pragma: no cover
    RegradeRequestView = None  # type: ignore[assignment]
    RegradeReviewView = None  # type: ignore[assignment]
