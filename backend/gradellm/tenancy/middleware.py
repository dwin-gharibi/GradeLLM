from __future__ import annotations

from django.utils.deprecation import MiddlewareMixin

from gradellm.tenancy.resolution import resolve_tenant


class TenantMiddleware(MiddlewareMixin):
    def process_request(self, request) -> None:
        request.tenant = None
        request.membership = None

        user = getattr(request, "user", None)
        if getattr(user, "is_authenticated", False):
            tenant, membership = resolve_tenant(request)
            if tenant is not None:
                request._gradellm_tenant = tenant
                request._gradellm_principal = ("user", getattr(user, "pk", None))
                request.tenant = tenant
                request.membership = membership
