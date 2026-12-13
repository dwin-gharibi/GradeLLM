from __future__ import annotations

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from gradellm.tenancy.resolution import attach_tenant, has_permission


class HasTenant(BasePermission):
    message = (
        "No tenant is associated with this request. Send an X-Tenant header "
        "naming a tenant you belong to, or authenticate with an API key."
    )

    def has_permission(self, request, view) -> bool:
        if not getattr(request.user, "is_authenticated", False):
            return False
        return attach_tenant(request) is not None


def RequirePermission(permission: str) -> type[BasePermission]:  # noqa: N802
    class _RequirePermission(BasePermission):
        message = f"This action requires the '{permission}' permission."

        def has_permission(self, request, view) -> bool:
            attach_tenant(request)
            return has_permission(request, permission)

    _RequirePermission.__name__ = f"RequirePermission_{permission.replace('.', '_')}"
    return _RequirePermission


def require_delegable(request, permissions) -> None:
    def held(permission):
        if permission in {"run.read_own", "submission.read_own"}:
            return has_permission(request, permission) or has_permission(
                request, permission.removesuffix("_own")
            )
        return has_permission(request, permission)

    if any(not held(permission) for permission in permissions):
        raise PermissionDenied("you cannot delegate authority outside your own permissions")


def RequireAnyPermission(*permissions: str) -> type[BasePermission]:  # noqa: N802
    joined = "' or '".join(permissions)

    class _RequireAnyPermission(BasePermission):
        message = f"This action requires one of: '{joined}'."

        def has_permission(self, request, view) -> bool:
            attach_tenant(request)
            return any(has_permission(request, perm) for perm in permissions)

    _RequireAnyPermission.__name__ = "RequireAnyPermission_" + "_".join(
        p.replace(".", "_") for p in permissions
    )
    return _RequireAnyPermission
