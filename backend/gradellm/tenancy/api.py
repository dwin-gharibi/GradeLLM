from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.params import object_body
from gradellm.api.permissions import HasTenant, RequirePermission, require_delegable
from gradellm.tenancy.models import ROLE_PERMISSIONS, ApiKey, AuditLog, Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key, record_audit, rotate_api_key

ROLE_RANK = {
    Role.OWNER: 5,
    Role.ADMIN: 4,
    Role.INSTRUCTOR: 3,
    Role.SERVICE: 2,
    Role.GRADER: 2,
    Role.VIEWER: 1,
    Role.STUDENT: 0,
}


def _rank(role: str) -> int:
    return ROLE_RANK.get(role, 0)


def _actor_rank(request) -> int:
    membership = getattr(request, "membership", None)
    if membership is not None:
        return _rank(membership.role)
    scopes = getattr(getattr(request.user, "api_key", None), "scopes", []) or []
    return ROLE_RANK[Role.OWNER] if "*" in scopes else 0


class MembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = (
            "id",
            "email",
            "username",
            "role",
            "extra_permissions",
            "permissions",
            "created_at",
        )
        read_only_fields = ("id", "email", "username", "permissions", "created_at")

    def get_permissions(self, membership: Membership) -> list[str]:
        return sorted(membership.permissions)


class MembershipCreateSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Role.choices)
    extra_permissions = serializers.ListField(
        child=serializers.CharField(), required=False, default=list
    )


class MembershipViewSet(viewsets.ModelViewSet):
    queryset = Membership.objects.none()
    serializer_class = MembershipSerializer
    permission_classes = [HasTenant, RequirePermission("tenant.manage")]

    def get_queryset(self):
        return (
            Membership.objects.filter(tenant=self.request.tenant)
            .select_related("user")
            .order_by("role", "user__email")
        )

    def _guard_grant(self, request, role: str) -> None:
        if _rank(role) > _actor_rank(request):
            raise PermissionDenied(
                f"you cannot grant '{role}', which carries more authority than your own role"
            )

    def _lock_for_change(self, request):
        Tenant.objects.select_for_update().get(pk=request.tenant.pk)
        if request.membership is not None:
            request.membership = Membership.objects.filter(pk=request.membership.pk).first()
            if not request.membership or not request.membership.has_permission("tenant.manage"):
                raise PermissionDenied("membership management access required")

    def _guard_member(self, request, role, extras):
        self._guard_grant(request, role)
        require_delegable(request, ROLE_PERMISSIONS[role] | frozenset(extras))

    def _guard_last_owner(self, membership: Membership, *, new_role: str | None = None) -> None:
        if membership.role != Role.OWNER or new_role == Role.OWNER:
            return
        remaining = (
            Membership.objects.filter(tenant=membership.tenant, role=Role.OWNER)
            .exclude(pk=membership.pk)
            .exists()
        )
        if not remaining:
            raise ValidationError(
                {
                    "role": (
                        "this is the tenant's only owner. Promote somebody else first - "
                        "there is no way back into a tenant that has none."
                    )
                }
            )

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        payload = MembershipCreateSerializer(data=object_body(request))
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        self._lock_for_change(request)
        self._guard_member(request, data["role"], data["extra_permissions"])

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            email__iexact=data["email"],
            defaults={"email": data["email"], "username": data["email"].lower()[:150]},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])

        if Membership.objects.filter(tenant=request.tenant, user=user).exists():
            raise ValidationError({"email": "that person is already a member of this tenant"})

        membership = Membership.objects.create(
            tenant=request.tenant,
            user=user,
            role=data["role"],
            extra_permissions=data.get("extra_permissions") or [],
        )
        record_audit(
            tenant=request.tenant,
            action="tenant.member.added",
            actor=request.user,
            target=membership,
            payload={
                "email": data["email"],
                "role": data["role"],
                "created_local_account": created,
            },
        )
        return Response(MembershipSerializer(membership).data, status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self._lock_for_change(request)
        membership = self.get_object()
        self._guard_member(request, membership.role, membership.extra_permissions)
        payload = MembershipCreateSerializer(data=object_body(request), partial=True)
        payload.is_valid(raise_exception=True)
        role = payload.validated_data.get("role", membership.role)
        extras = payload.validated_data.get("extra_permissions", membership.extra_permissions)
        self._guard_member(request, role, extras)
        self._guard_last_owner(membership, new_role=role)

        membership.role = role
        membership.extra_permissions = extras
        membership.save(update_fields=["role", "extra_permissions"])
        record_audit(
            tenant=request.tenant,
            action="tenant.member.role_changed",
            actor=request.user,
            target=membership,
            payload={"role": role},
        )
        return Response(MembershipSerializer(membership).data)

    def partial_update(self, request, *args, **kwargs):
        return self.update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        self._lock_for_change(request)
        membership = self.get_object()
        self._guard_member(request, membership.role, membership.extra_permissions)
        self._guard_last_owner(membership)
        record_audit(
            tenant=request.tenant,
            action="tenant.member.removed",
            actor=request.user,
            target=membership,
            payload={"email": membership.user.email, "role": membership.role},
        )
        membership.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ApiKeySerializer(serializers.ModelSerializer):
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = ApiKey
        fields = (
            "id",
            "name",
            "prefix",
            "scopes",
            "last_used_at",
            "expires_at",
            "revoked_at",
            "is_active",
            "created_at",
        )
        read_only_fields = fields


class ApiKeyCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=128)
    scopes = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    expires_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_expires_at(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError("an expiry in the past issues a dead key")
        return value


class ApiKeyViewSet(viewsets.ModelViewSet):
    queryset = ApiKey.objects.none()
    serializer_class = ApiKeySerializer
    permission_classes = [HasTenant, RequirePermission("tenant.manage")]
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return ApiKey.objects.filter(tenant=self.request.tenant)

    def create(self, request, *args, **kwargs):
        payload = ApiKeyCreateSerializer(data=object_body(request))
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        if "*" in (data.get("scopes") or []) and _actor_rank(request) < ROLE_RANK[Role.OWNER]:
            raise PermissionDenied("only an owner may issue a key with unrestricted scope")

        require_delegable(request, data.get("scopes") or [])
        record, raw = issue_api_key(
            tenant=request.tenant,
            name=data["name"],
            scopes=data.get("scopes") or [],
            expires_at=data.get("expires_at"),
        )
        record_audit(
            tenant=request.tenant,
            action="tenant.api_key.issued",
            actor=request.user,
            target=record,
            payload={"name": data["name"], "scopes": data.get("scopes") or []},
        )
        return Response(
            {
                "key": ApiKeySerializer(record).data,
                "secret": raw,
                "warning": "This is the only time the secret is shown. Store it now.",
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def rotate(self, request, pk=None):
        record = self.get_object()
        require_delegable(request, record.scopes)
        secret = rotate_api_key(record)
        record_audit(
            tenant=request.tenant,
            action="tenant.api_key.rotated",
            actor=request.user,
            target=record,
            payload={"name": record.name},
        )
        return Response(
            {
                "key": ApiKeySerializer(record).data,
                "secret": secret,
                "warning": "The previous secret stopped working the moment this was issued.",
            }
        )

    def destroy(self, request, *args, **kwargs):
        record = self.get_object()
        require_delegable(request, record.scopes)
        record.revoked_at = timezone.now()
        record.save(update_fields=["revoked_at"])
        record_audit(
            tenant=request.tenant,
            action="tenant.api_key.revoked",
            actor=request.user,
            target=record,
            payload={"name": record.name},
        )
        return Response(ApiKeySerializer(record).data)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.SerializerMethodField()

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "action",
            "actor_email",
            "actor_label",
            "target_type",
            "target_id",
            "payload",
            "ip_address",
            "created_at",
        )
        read_only_fields = fields

    def get_actor_email(self, entry: AuditLog) -> str:
        return getattr(entry.actor, "email", "") or ""


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.none()
    serializer_class = AuditLogSerializer
    permission_classes = [HasTenant, RequirePermission("tenant.manage")]
    filterset_fields = ["action"]
    search_fields = ["action", "actor_label", "target_type", "target_id"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        return (
            AuditLog.objects.filter(tenant=self.request.tenant)
            .select_related("actor")
            .order_by("-created_at", "-id")
        )

    @action(detail=False, methods=["get"])
    def actions(self, request):
        from django.db.models import Count

        rows = (
            AuditLog.objects.filter(tenant=request.tenant)
            .values("action")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        return Response({"actions": list(rows)})


class RoleCatalogueEntrySerializer(serializers.Serializer):
    value = serializers.CharField()
    label = serializers.CharField()
    rank = serializers.IntegerField()
    permissions = serializers.ListField(child=serializers.CharField())
    unrestricted = serializers.BooleanField()


class RoleCatalogueSerializer(serializers.Serializer):
    roles = RoleCatalogueEntrySerializer(many=True)
    your_rank = serializers.IntegerField()


class RoleCatalogueView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    @extend_schema(responses=RoleCatalogueSerializer)
    def get(self, request):
        return Response(
            {
                "roles": [
                    {
                        "value": role,
                        "label": label,
                        "rank": ROLE_RANK.get(role, 0),
                        "permissions": sorted(ROLE_PERMISSIONS.get(role, [])),
                        "unrestricted": "*" in ROLE_PERMISSIONS.get(role, []),
                    }
                    for role, label in Role.choices
                ],
                "your_rank": _actor_rank(request),
            }
        )


__all__ = [
    "ROLE_RANK",
    "ApiKeyViewSet",
    "AuditLogViewSet",
    "MembershipViewSet",
    "RoleCatalogueView",
]
