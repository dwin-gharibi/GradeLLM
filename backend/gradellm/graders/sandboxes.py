from __future__ import annotations

import math
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Count
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.graders.models import SandboxProfile
from gradellm.graders.tasks import check_key, check_sandbox
from gradellm.tenancy.services import record_audit


class SandboxProfileSerializer(serializers.ModelSerializer):
    assigned_count = serializers.SerializerMethodField()
    configured = serializers.SerializerMethodField()
    target = serializers.SlugField(max_length=64, required=False)
    cpus = serializers.FloatField(min_value=0.1, max_value=8, required=False)
    memory_mb = serializers.IntegerField(min_value=64, max_value=8192, required=False)
    timeout_s = serializers.IntegerField(min_value=1, max_value=3600, required=False)
    max_commands = serializers.IntegerField(min_value=1, max_value=200, required=False)

    class Meta:
        model = SandboxProfile
        fields = (
            "id",
            "title",
            "provider",
            "target",
            "timeout_s",
            "memory_mb",
            "cpus",
            "max_commands",
            "is_active",
            "configured",
            "assigned_count",
        )

    def get_assigned_count(self, obj) -> int:
        if hasattr(obj, "reviewer_count"):
            return obj.reviewer_count
        return obj.reviewers.count()

    def get_configured(self, obj) -> bool:
        return bool(obj.driver(self.context["request"].tenant.slug))

    def validate_cpus(self, value):
        if not math.isfinite(value):
            raise serializers.ValidationError("Enter a finite CPU limit.")
        return value

    def validate(self, attrs):
        if self.instance is None:
            attrs.setdefault("target", attrs["provider"])
        elif (
            any(
                attrs.get(field, getattr(self.instance, field)) != getattr(self.instance, field)
                for field in ("target", "provider")
            )
            and self.instance.reviewers.exists()
        ):
            raise serializers.ValidationError(
                {"target": "Reassign the reviewers before changing this target."}
            )
        return attrs


class SandboxCheckSerializer(serializers.Serializer):
    check_id = serializers.UUIDField(required=False)
    status = serializers.ChoiceField(choices=["pending", "passed", "failed"])
    provider = serializers.CharField()
    detail = serializers.CharField()
    elapsed_ms = serializers.IntegerField(required=False)


class SandboxProfileViewSet(viewsets.ModelViewSet):
    queryset = SandboxProfile.objects.none()
    serializer_class = SandboxProfileSerializer

    def get_permissions(self):
        scope = (
            "rubric.read"
            if self.action in {"list", "retrieve", "metadata"}
            else "tenant.manage"
        )
        return [HasTenant(), RequirePermission(scope)()]

    def get_queryset(self):
        qs = SandboxProfile.objects.filter(tenant=self.request.tenant)
        if self.action in {"partial_update", "update", "destroy"}:
            return qs.select_for_update()
        return qs.annotate(reviewer_count=Count("reviewers")).order_by("title", "pk")

    @extend_schema(
        methods=["GET"],
        parameters=[OpenApiParameter("check_id", uuid.UUID, required=True)],
        responses=SandboxCheckSerializer,
    )
    @extend_schema(methods=["POST"], request=None, responses={202: SandboxCheckSerializer})
    @action(detail=True, methods=["get", "post"])
    def check(self, request, pk=None):
        profile = self.get_object()
        if request.method == "GET":
            try:
                check_id = uuid.UUID(request.query_params.get("check_id", ""))
            except ValueError:
                raise serializers.ValidationError(
                    {"check_id": "Enter the ID of the check."}
                ) from None
            result = cache.get(check_key(profile.tenant_id, profile.pk, check_id))
            if not result:
                return Response({"detail": "Check not found or expired."}, status=404)
            return Response(result)
        if request.data:
            raise serializers.ValidationError(
                {"detail": "Connection checks do not accept custom commands or files."}
            )
        if not profile.is_active or not profile.driver(request.tenant.slug):
            raise serializers.ValidationError(
                {"detail": "Choose an active, configured sandbox first."}
            )
        if settings.CELERY_TASK_ALWAYS_EAGER:
            return Response(
                {"detail": "Connection checks require a separate runner."}, status=503
            )
        if not cache.add(f"sandbox-check:rate:{profile.tenant_id}", 1, timeout=15):
            return Response(
                {"detail": "Wait 15 seconds between checks in this workspace."}, status=429
            )
        check_id = str(uuid.uuid4())
        key = check_key(profile.tenant_id, profile.pk, check_id)
        pending = {
            "status": "pending",
            "provider": profile.provider,
            "detail": "Waiting for the runner.",
        }
        cache.set(key, pending, timeout=180)
        self._audit(profile, "checked")
        try:
            check_sandbox.apply_async(
                args=[
                    str(profile.tenant_id),
                    str(profile.pk),
                    check_id,
                    profile.updated_at.isoformat(),
                ],
                queue="runner",
                expires=90,
                retry=False,
            )
        except Exception:
            cache.delete(key)
            return Response({"detail": "The runner queue is unavailable."}, status=503)
        return Response({**pending, "check_id": check_id}, status=202)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        return super().destroy(request, *args, **kwargs)

    @transaction.atomic
    def perform_create(self, serializer):
        self._save(serializer, "created")

    def perform_update(self, serializer):
        self._save(serializer, "updated")

    def _save(self, serializer, event):
        try:
            obj = serializer.save(tenant=self.request.tenant)
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"title": "Choose a unique sandbox name."}
            ) from exc
        self._audit(obj, event)

    def perform_destroy(self, instance):
        if instance.reviewers.exists():
            raise serializers.ValidationError(
                {"detail": "Reassign the reviewers before deleting this sandbox."}
            )
        self._audit(instance, "deleted")
        instance.delete()

    def _audit(self, obj, event):
        record_audit(
            tenant=self.request.tenant,
            actor=self.request.user,
            action=f"sandbox.profile.{event}",
            target=obj,
            payload={
                key: getattr(obj, key)
                for key in (
                    "title",
                    "provider",
                    "target",
                    "timeout_s",
                    "memory_mb",
                    "cpus",
                    "max_commands",
                    "is_active",
                )
            },
        )
