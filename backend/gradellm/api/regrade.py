from __future__ import annotations

import hashlib

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.generics import GenericAPIView, ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.api.throttling import ResilientAnonRateThrottle
from gradellm.boards.api import ShareThrottle
from gradellm.boards.models import RegradeRequest, RegradeStatus
from gradellm.boards.services import usable_link
from gradellm.evaluation.models import EvaluationRun
from gradellm.tenancy.services import record_audit

LISTED = 50
RESOLUTIONS = [choice for choice in RegradeStatus.choices if choice[0] != RegradeStatus.PENDING]


class RegradesDisabled(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Regrade requests are disabled."


class RegradeConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "A regrade request for this grade is already waiting for a reply."


class RegradeThrottle(ResilientAnonRateThrottle):
    scope = "regrade"

    def get_cache_key(self, request, view) -> str:
        token = hashlib.sha256(view.kwargs["token"].encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": token}


class RegradeErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()


class RegradeRequestSerializer(serializers.ModelSerializer):
    run_id = serializers.UUIDField()
    reason = serializers.CharField(min_length=10, max_length=2000)

    class Meta:
        model = RegradeRequest
        fields = (
            "id",
            "run_id",
            "criterion_key",
            "reason",
            "status",
            "resolution_note",
            "created_at",
            "resolved_at",
        )
        read_only_fields = ("id", "status", "resolution_note", "created_at", "resolved_at")


class RegradeReviewSerializer(RegradeRequestSerializer):
    learner_name = serializers.CharField(source="learner.display_name", read_only=True)
    assignment = serializers.CharField(source="run.submission.assignment.title", read_only=True)

    class Meta(RegradeRequestSerializer.Meta):
        fields = (*RegradeRequestSerializer.Meta.fields, "learner_name", "assignment")
        read_only_fields = fields


class RegradeResolutionSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RESOLUTIONS)
    resolution_note = serializers.CharField(max_length=2000)


def require_enabled() -> None:
    if not settings.GRADELLM["REGRADE_REQUESTS"]:
        raise RegradesDisabled


TOKEN = OpenApiParameter("token", str, OpenApiParameter.PATH, description="Participant token.")


class RegradeRequestView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get_throttles(self):
        kinds = [ShareThrottle]
        if self.request.method == "POST":
            kinds.append(RegradeThrottle)
        return [kind() for kind in kinds]

    def link(self, token: str):
        require_enabled()
        link = usable_link(token)
        if link is None:
            raise NotFound("That link is no longer valid.")
        return link

    @extend_schema(
        operation_id="participants_regrades_list",
        tags=["Regrades"],
        summary="List regrade requests for a participant link",
        parameters=[TOKEN],
        responses={
            200: RegradeRequestSerializer(many=True),
            404: RegradeErrorSerializer,
            503: RegradeErrorSerializer,
        },
    )
    def get(self, request, token: str):
        link = self.link(token)
        rows = RegradeRequest.objects.filter(tenant_id=link.tenant_id, learner=link.learner)
        return Response(
            RegradeRequestSerializer(rows[:LISTED], many=True).data,
            headers={"Cache-Control": "private, no-store"},
        )

    @extend_schema(
        operation_id="participants_regrades_create",
        tags=["Regrades"],
        summary="Ask for a released grade to be reviewed",
        parameters=[TOKEN],
        request=RegradeRequestSerializer,
        responses={
            201: RegradeRequestSerializer,
            400: RegradeErrorSerializer,
            404: RegradeErrorSerializer,
            409: RegradeErrorSerializer,
            429: RegradeErrorSerializer,
            503: RegradeErrorSerializer,
        },
    )
    def post(self, request, token: str):
        link = self.link(token)
        body = RegradeRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        run = (
            EvaluationRun.objects.select_related("rubric")
            .filter(
                pk=body.validated_data["run_id"],
                tenant_id=link.tenant_id,
                submission__learner=link.learner,
                grade__released_at__isnull=False,
            )
            .first()
        )
        if run is None:
            raise NotFound("That grade is not available for a regrade request.")
        key = body.validated_data.get("criterion_key", "")
        if key and not run.rubric.criteria.filter(key=key).exists():
            raise ValidationError({"criterion_key": "This grade has no such criterion."})
        try:
            with transaction.atomic():
                record = RegradeRequest.objects.create(
                    tenant=link.tenant,
                    learner=link.learner,
                    run=run,
                    criterion_key=key,
                    reason=body.validated_data["reason"],
                )
        except IntegrityError as exc:
            raise RegradeConflict from exc
        return Response(RegradeRequestSerializer(record).data, status=status.HTTP_201_CREATED)


class RegradeReviewView(ListAPIView):
    permission_classes = [HasTenant, RequirePermission("run.read")]
    serializer_class = RegradeReviewSerializer
    queryset = RegradeRequest.objects.none()
    filter_backends = []

    def get_queryset(self):
        require_enabled()
        rows = RegradeRequest.objects.filter(tenant=self.request.tenant).select_related(
            "learner", "run__submission__assignment"
        )
        wanted = self.request.query_params.get("status")
        if wanted:
            if wanted not in RegradeStatus.values:
                raise ValidationError({"status": "Choose pending, approved or rejected."})
            rows = rows.filter(status=wanted)
        return rows

    @extend_schema(
        operation_id="regrades_list",
        tags=["Regrades"],
        summary="List regrade requests in this workspace",
        parameters=[OpenApiParameter("status", str, enum=RegradeStatus.values)],
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class RegradeResolveView(GenericAPIView):
    permission_classes = [HasTenant, RequirePermission("run.override")]
    serializer_class = RegradeResolutionSerializer
    queryset = RegradeRequest.objects.none()

    @extend_schema(
        operation_id="regrades_resolve",
        tags=["Regrades"],
        summary="Close a regrade request with an explanation",
        description=(
            "Records the decision for the learner. It does not change the grade; "
            "correct the score from the run."
        ),
        request=RegradeResolutionSerializer,
        responses={
            200: RegradeReviewSerializer,
            400: RegradeErrorSerializer,
            404: RegradeErrorSerializer,
            409: RegradeErrorSerializer,
            503: RegradeErrorSerializer,
        },
    )
    @transaction.atomic
    def post(self, request, pk):
        require_enabled()
        body = RegradeResolutionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        record = (
            RegradeRequest.objects.select_for_update(of=("self",))
            .select_related("learner", "run__submission__assignment")
            .filter(pk=pk, tenant=request.tenant)
            .first()
        )
        if record is None:
            raise NotFound("Regrade request not found.")
        if record.status != RegradeStatus.PENDING:
            raise RegradeConflict("This regrade request was already closed.")
        record.status = body.validated_data["status"]
        record.resolution_note = body.validated_data["resolution_note"]
        record.resolved_at = timezone.now()
        record.resolved_by = request.user if getattr(request.user, "pk", None) else None
        record.save()
        record_audit(
            tenant=request.tenant,
            action=f"regrade.{record.status}",
            actor=request.user,
            target=record,
            payload={"run": str(record.run_id), "note": record.resolution_note},
        )
        return Response(RegradeReviewSerializer(record).data)


__all__ = ["RegradeRequestView", "RegradeResolveView", "RegradeReviewView"]
