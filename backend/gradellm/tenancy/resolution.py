from __future__ import annotations

import structlog

logger = structlog.get_logger(__name__)

TENANT_HEADER = "HTTP_X_TENANT"

_UNRESOLVED = object()


def _principal_key(request) -> tuple[str, object]:
    api_key = getattr(request, "api_key", None)
    if api_key is not None:
        return ("api_key", getattr(api_key, "pk", None))
    user = getattr(request, "user", None)
    if getattr(user, "is_authenticated", False) and getattr(user, "pk", None) is not None:
        return ("user", user.pk)
    return ("anon", None)


def resolve_tenant(request) -> tuple[object | None, object | None]:
    api_key = getattr(request, "api_key", None)
    if api_key is not None:
        requested = _requested_slug(request)
        if requested and requested != api_key.tenant.slug:
            return None, None
        if not getattr(api_key.tenant, "is_active", True):
            logger.warning("tenancy.inactive_tenant", tenant=str(api_key.tenant))
            return None, None
        return api_key.tenant, None

    user = getattr(request, "user", None)
    if not getattr(user, "is_authenticated", False) or getattr(user, "pk", None) is None:
        return None, None

    from gradellm.tenancy.models import Membership

    memberships = list(
        Membership.objects.filter(user=user, tenant__is_active=True).select_related("tenant")
    )
    if not memberships:
        return None, None

    requested = _requested_slug(request)
    if requested:
        for membership in memberships:
            if membership.tenant.slug == requested:
                return membership.tenant, membership
        logger.warning("tenancy.denied", user=str(user), requested=requested)
        return None, None

    if len(memberships) == 1:
        return memberships[0].tenant, memberships[0]

    return None, None


def attach_tenant(request) -> object | None:
    principal = _principal_key(request)
    cached = getattr(request, "_gradellm_tenant", _UNRESOLVED)
    cached_principal = getattr(request, "_gradellm_principal", _UNRESOLVED)
    if cached is not _UNRESOLVED and cached_principal == principal:
        return cached

    tenant, membership = resolve_tenant(request)

    for target in filter(None, (request, getattr(request, "_request", None))):
        target._gradellm_tenant = tenant
        target._gradellm_principal = principal
        target.tenant = tenant
        target.membership = membership

    return tenant


def _requested_slug(request) -> str:
    meta = getattr(request, "META", None) or {}
    return (meta.get(TENANT_HEADER) or "").strip()


def has_permission(request, permission: str) -> bool:
    membership = getattr(request, "membership", None)
    if membership is not None:
        return membership.has_permission(permission)

    user = getattr(request, "user", None)
    if hasattr(user, "has_permission"):
        return user.has_permission(permission)
    return bool(getattr(user, "is_superuser", False))
