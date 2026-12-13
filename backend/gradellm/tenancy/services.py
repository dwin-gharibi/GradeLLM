from __future__ import annotations

import hashlib
import secrets

from django.db import transaction

from gradellm.tenancy.models import ApiKey, AuditLog, Membership, Tenant

KEY_PREFIX = "glm"
_PREFIX_LEN = 8


def _hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@transaction.atomic
def issue_api_key(
    *, tenant: Tenant, name: str, scopes: list[str] | None = None, expires_at=None
) -> tuple[ApiKey, str]:
    secret = secrets.token_urlsafe(32)
    raw = f"{KEY_PREFIX}_{secret}"
    record = ApiKey.objects.create(
        tenant=tenant,
        name=name,
        prefix=raw[:_PREFIX_LEN],
        hashed_key=_hash_key(raw),
        scopes=scopes or [],
        expires_at=expires_at,
    )
    return record, raw


@transaction.atomic
def rotate_api_key(record: ApiKey) -> str:
    secret = secrets.token_urlsafe(32)
    raw = f"{KEY_PREFIX}_{secret}"
    record.prefix = raw[:_PREFIX_LEN]
    record.hashed_key = _hash_key(raw)
    record.save(update_fields=["prefix", "hashed_key", "updated_at"])
    return raw


def resolve_api_key(raw: str) -> ApiKey | None:
    if not raw:
        return None
    candidates = ApiKey.objects.filter(
        prefix=raw[:_PREFIX_LEN], revoked_at__isnull=True, tenant__is_active=True
    ).select_related("tenant")
    digest = _hash_key(raw)
    for candidate in candidates:
        if (
            secrets.compare_digest(candidate.hashed_key, digest)
            and candidate.is_active
            and candidate.tenant.is_active
        ):
            return candidate
    return None


def record_audit(
    *,
    tenant: Tenant,
    action: str,
    actor=None,
    target: object | None = None,
    payload: dict | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    target_type = type(target).__name__ if target is not None else ""
    target_id = str(getattr(target, "pk", "")) if target is not None else ""
    return AuditLog.objects.create(
        tenant=tenant,
        actor=actor if getattr(actor, "pk", None) else None,
        actor_label=str(actor) if actor is not None else "",
        action=action,
        target_type=target_type,
        target_id=target_id,
        payload=payload or {},
        ip_address=ip_address,
    )


def membership_for(user, tenant: Tenant) -> Membership | None:
    if not getattr(user, "is_authenticated", False):
        return None
    return Membership.objects.filter(user=user, tenant=tenant).first()
