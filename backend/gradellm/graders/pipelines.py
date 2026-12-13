from uuid import uuid4

from django.db import transaction
from django.db.models import Exists, OuterRef
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.core.enums import JudgeMode, Modality
from gradellm.graders.comparison import compare_versions
from gradellm.judges.base import judge_registry
from gradellm.judges.consensus import MAX_PARALLEL_JUDGES
from gradellm.rubrics.models import Criterion, Rubric
from gradellm.tenancy.services import record_audit


class BranchSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=100)
    criterion = serializers.CharField(max_length=4000)
    judge = serializers.CharField(max_length=128)
    points = serializers.IntegerField(min_value=1, max_value=1000)

    def validate_judge(self, value):
        if value not in judge_registry:
            raise serializers.ValidationError("Choose a registered judge.")
        return value


class StageSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=100)
    branches = BranchSerializer(many=True, min_length=1, max_length=MAX_PARALLEL_JUDGES)


class PipelineSerializer(serializers.Serializer):
    id = serializers.UUIDField(read_only=True)
    slug = serializers.CharField(read_only=True)
    version = serializers.IntegerField(read_only=True)
    is_latest = serializers.BooleanField(read_only=True, default=True)
    total_points = serializers.FloatField(read_only=True)
    pass_threshold = serializers.FloatField(min_value=0, max_value=1, required=False)
    review_confidence_threshold = serializers.FloatField(
        min_value=0, max_value=1, required=False
    )
    judge_mode = serializers.ChoiceField(choices=JudgeMode.choices, required=False)
    title = serializers.CharField(max_length=150)
    stages = StageSerializer(
        many=True, min_length=1, max_length=8, source="metadata.grading_stages"
    )

    def create(self, validated_data):
        parent = validated_data.get("parent")
        stages = validated_data["metadata"]["grading_stages"]
        if parent:
            for field in ("judge_mode", "pass_threshold", "review_confidence_threshold"):
                validated_data.setdefault(field, getattr(parent, field))
        criteria = []
        for number, stage in enumerate(stages, start=1):
            for index, branch in enumerate(stage["branches"], start=1):
                criteria.append(
                    Criterion(
                        tenant=validated_data["tenant"],
                        key=f"stage-{number}-branch-{index}",
                        title=branch["title"],
                        description=branch["criterion"],
                        weight=branch["points"],
                        order=len(criteria),
                        modality_weights={Modality.JUDGE: 1},
                    )
                )
        rubric = Rubric.objects.create(
            **validated_data,
            slug=parent.slug if parent else f"pipeline-{uuid4().hex[:12]}",
            version=parent.version + 1 if parent else 1,
            total_points=sum(row.weight for row in criteria),
            is_locked=True,
        )
        for row in criteria:
            row.rubric = rubric
        Criterion.objects.bulk_create(criteria)
        rubric.refresh_fingerprint()
        return rubric


class VersionConflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "A newer version exists. Open the latest pipeline before saving."


class PipelineViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    serializer_class = PipelineSerializer
    queryset = Rubric.objects.none()

    def get_permissions(self):
        permission = "rubric.write" if self.action in {"create", "versions"} else "rubric.read"
        permissions = [HasTenant(), RequirePermission(permission)()]
        if self.action == "comparison":
            permissions.extend(
                [RequirePermission("run.read")(), RequirePermission("analytics.read")()]
            )
        return permissions

    def get_queryset(self):
        rows = Rubric.objects.filter(
            tenant=self.request.tenant, metadata__has_key="grading_stages"
        )
        newer = rows.filter(slug=OuterRef("slug"), version__gt=OuterRef("version"))
        return rows.annotate(is_latest=~Exists(newer)).order_by("-created_at", "-id")

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "baseline",
                int,
                description="Earlier version number. Defaults to the preceding version.",
            )
        ],
        description="Compare the latest terminal runs of two pipeline versions for up to 100 shared submissions.",
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=True, methods=["get"], pagination_class=None)
    def comparison(self, request, pk=None):
        candidate = self.get_object()
        query = serializers.IntegerField(min_value=1, max_value=candidate.version - 1)
        baseline_number = query.run_validation(
            request.query_params.get("baseline", candidate.version - 1)
        )
        baseline = (
            self.get_queryset().filter(slug=candidate.slug, version=baseline_number).first()
        )
        if baseline is None:
            raise serializers.ValidationError(
                {"baseline": "Choose an earlier version of this pipeline."}
            )
        return Response(compare_versions(candidate=candidate, baseline=baseline))

    @transaction.atomic
    def create(self, request):
        return self._publish(request)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def versions(self, request, pk=None):
        parent = self.get_object()
        Rubric.objects.select_for_update().get(pk=parent.pk)
        if self.get_queryset().filter(slug=parent.slug, version__gt=parent.version).exists():
            raise VersionConflict()
        return self._publish(request, parent)

    def _publish(self, request, parent=None):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rubric = serializer.save(tenant=request.tenant, parent=parent)
        record_audit(
            tenant=request.tenant,
            action="pipeline.published",
            actor=request.user,
            target=rubric,
            payload={"slug": rubric.slug, "version": rubric.version},
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)
