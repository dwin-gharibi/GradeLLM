from __future__ import annotations

import structlog
from django.http import FileResponse, HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.evaluation.models import EvaluationRun
from gradellm.exports import services
from gradellm.exports.base import ExportScope, exporter_registry
from gradellm.exports.models import ExportJob
from gradellm.exports.serializers import ExportJobCreateSerializer, ExportJobSerializer
from gradellm.exports.signing import InvalidDownloadToken, resolve_token
from gradellm.submissions.models import Assignment

logger = structlog.get_logger(__name__)

REDACT_PARAM = "redact"
REDACTION_PARAMETER = OpenApiParameter(
    REDACT_PARAM,
    bool,
    default=False,
    description="Pseudonymize learner identities and scrub known identifiers from free text.",
)
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _wants_redaction(request) -> bool:
    return str(request.query_params.get(REDACT_PARAM, "")).lower() in ("1", "true", "yes", "on")


def _as_response(result, *, inline: bool) -> HttpResponse:
    disposition = "inline" if inline else "attachment"
    response = HttpResponse(result.data, content_type=result.media_type)
    response["Content-Disposition"] = f'{disposition}; filename="{result.filename}"'
    response["Content-Length"] = str(result.size_bytes)
    response["Cache-Control"] = "private, no-store"
    if result.metadata.get("redacted"):
        response["X-GradeLLM-Redacted"] = "true"
    return response


class ExportFormatSerializer(serializers.Serializer):
    name = serializers.CharField(help_text="Use this exact value as format_name.")
    title = serializers.CharField()
    version = serializers.CharField()
    scope = serializers.CharField()
    extension = serializers.CharField()
    media_type = serializers.CharField()


class ExportFormatsSerializer(serializers.Serializer):
    formats = ExportFormatSerializer(many=True)


class ExportErrorSerializer(serializers.Serializer):
    detail = serializers.CharField()


class ExportFormatsView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.read")]

    @extend_schema(
        parameters=[OpenApiParameter("scope", enum=list(ExportScope.ALL))],
        responses={200: ExportFormatsSerializer, 400: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        scope = request.query_params.get("scope")
        if scope and scope not in ExportScope.ALL:
            raise ValidationError({"scope": f"must be one of {', '.join(ExportScope.ALL)}"})
        return Response({"formats": services.available_exporters(scope)})


class ExportSnapshotSerializer(serializers.Serializer):
    schema_version = serializers.CharField()
    scope = serializers.CharField()
    generated_at = serializers.DateTimeField()
    redacted = serializers.BooleanField()
    filename_stem = serializers.CharField()
    run = serializers.DictField()
    learner = serializers.DictField()


class RunExportSnapshotSerializer(ExportSnapshotSerializer):
    language = serializers.CharField()
    is_rtl = serializers.BooleanField()
    tenant = serializers.DictField()
    assignment = serializers.DictField()
    rubric = serializers.DictField()
    submission = serializers.DictField()
    grade = serializers.DictField()
    criteria = serializers.ListField(child=serializers.DictField())
    feedback = serializers.DictField()
    overrides = serializers.ListField(child=serializers.DictField())


class EvidenceExportSnapshotSerializer(ExportSnapshotSerializer):
    columns = serializers.ListField(child=serializers.CharField())
    rows = serializers.ListField(child=serializers.DictField())
    links = serializers.ListField(child=serializers.DictField())


class RunExportView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.read")]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "format_name",
                location=OpenApiParameter.PATH,
                description="Registered run or evidence format, e.g. run.pdf or evidence.csv.",
            ),
            REDACTION_PARAMETER,
        ],
        responses={
            (200, "application/json"): PolymorphicProxySerializer(
                component_name="RunOrEvidenceSnapshot",
                serializers=[RunExportSnapshotSerializer, EvidenceExportSnapshotSerializer],
                resource_type_field_name=None,
            ),
            (200, "application/pdf"): OpenApiTypes.BINARY,
            (200, "application/x-ndjson"): OpenApiTypes.STR,
            (200, "text/csv"): OpenApiTypes.STR,
            (200, "text/html"): OpenApiTypes.STR,
            (200, "text/markdown"): OpenApiTypes.STR,
            404: ExportErrorSerializer,
        },
    )
    def get(self, request, run_id, format_name):
        exporter = exporter_registry.try_get(format_name)
        if exporter is None or exporter.scope not in (ExportScope.RUN, ExportScope.EVIDENCE):
            raise NotFound(f"unknown run export format: {format_name}")

        run = (
            EvaluationRun.objects.filter(tenant=request.tenant, id=run_id)
            .select_related("tenant", "rubric", "grade", "submission__learner")
            .first()
        )
        if run is None:
            raise NotFound("run not found")

        redact = _wants_redaction(request)
        if exporter.scope == ExportScope.EVIDENCE:
            result = services.export_evidence(run, format_name, redact=redact)
        else:
            result = services.export_run(run, format_name, redact=redact)

        logger.info(
            "export.run",
            run_id=str(run.id),
            format=format_name,
            redacted=redact,
            bytes=result.size_bytes,
        )
        return _as_response(result, inline=exporter.inline)


class AssignmentExportView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    MAX_SYNCHRONOUS_RUNS = 400

    @extend_schema(
        description=(
            "Export the latest graded run for each submission. For more than "
            f"{MAX_SYNCHRONOUS_RUNS} runs, create a bulk export job instead."
        ),
        parameters=[
            OpenApiParameter(
                "format_name",
                location=OpenApiParameter.PATH,
                description="Cohort or package format, e.g. cohort.xlsx or lms.canvas.",
            ),
            REDACTION_PARAMETER,
        ],
        responses={
            (200, "text/csv"): OpenApiTypes.STR,
            (200, "application/x-ndjson"): OpenApiTypes.STR,
            (200, XLSX_MEDIA_TYPE): OpenApiTypes.BINARY,
            (200, "application/zip"): OpenApiTypes.BINARY,
            400: ExportErrorSerializer,
            404: ExportErrorSerializer,
        },
    )
    def get(self, request, assignment_id, format_name):
        exporter = exporter_registry.try_get(format_name)
        if exporter is None or exporter.scope not in (ExportScope.COHORT, ExportScope.PACKAGE):
            raise NotFound(f"unknown cohort export format: {format_name}")

        assignment = Assignment.objects.filter(tenant=request.tenant, id=assignment_id).first()
        if assignment is None:
            raise NotFound("assignment not found")

        runs = services.runs_for_assignment(assignment)
        if len(runs) > self.MAX_SYNCHRONOUS_RUNS:
            raise ValidationError(
                {
                    "detail": (
                        f"{len(runs)} runs is too many to render in one request. "
                        f"POST to the export jobs endpoint instead."
                    )
                }
            )
        if not runs:
            raise NotFound("this assignment has no graded runs to export")

        redact = _wants_redaction(request)
        if exporter.scope == ExportScope.PACKAGE:
            result = services.export_package(runs, format_name, redact=redact)
        else:
            result = services.export_cohort(runs, format_name, redact=redact)

        logger.info(
            "export.cohort",
            assignment=assignment.slug,
            format=format_name,
            runs=len(runs),
            redacted=redact,
        )
        return _as_response(result, inline=exporter.inline)


class ExportLinkSerializer(serializers.Serializer):
    url = serializers.URLField()
    expires_at = serializers.DateTimeField(allow_null=True)
    size_bytes = serializers.IntegerField()


class ExportJobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ExportJobSerializer
    permission_classes = [HasTenant, RequirePermission("analytics.read")]
    queryset = ExportJob.objects.select_related("assignment", "tenant")

    def get_queryset(self):
        return self.queryset.filter(tenant=self.request.tenant)

    @extend_schema(
        description=(
            "Queue a ZIP archive for an assignment or a non-empty list of run IDs. "
            "Poll the job until ready, then use its signed download URL."
        ),
        request=ExportJobCreateSerializer,
        responses={
            202: ExportJobSerializer,
            400: OpenApiTypes.OBJECT,
            404: ExportErrorSerializer,
        },
    )
    def create(self, request, *args, **kwargs):
        payload = ExportJobCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        assignment = None
        if data.get("assignment"):
            assignment = Assignment.objects.filter(
                tenant=request.tenant, id=data["assignment"]
            ).first()
            if assignment is None:
                raise NotFound("assignment not found")

        run_ids = [str(value) for value in data.get("run_ids") or []]
        if run_ids:
            run_ids = list(dict.fromkeys(run_ids))
            if EvaluationRun.objects.filter(
                tenant=request.tenant, id__in=run_ids
            ).count() != len(run_ids):
                raise NotFound("one or more requested runs are unavailable")

        job = services.create_export_job(
            tenant=request.tenant,
            assignment=assignment,
            run_ids=run_ids,
            formats=data.get("formats") or None,
            redact=data.get("redact", False),
            requested_by=request.user if request.user.is_authenticated else None,
        )

        from gradellm.exports.tasks import build_export_archive

        build_export_archive.delay(str(job.id))
        job.refresh_from_db()
        return Response(
            self.get_serializer(job).data,
            status=status.HTTP_202_ACCEPTED,
        )

    @extend_schema(responses={200: ExportLinkSerializer, 400: ExportErrorSerializer})
    @action(detail=True, methods=["get"])
    def link(self, request, pk=None):
        job = self.get_object()
        if not job.is_downloadable:
            raise ValidationError({"detail": f"this export is {job.status}"})
        return Response(
            {
                "url": self.get_serializer(job).data["download_url"],
                "expires_at": job.expires_at,
                "size_bytes": job.size_bytes,
            }
        )


class ExportDownloadView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "token",
                location=OpenApiParameter.PATH,
                description="Signed token from the job download URL. Keep the URL private.",
            )
        ],
        responses={(200, "application/zip"): OpenApiTypes.BINARY, 403: ExportErrorSerializer},
    )
    def get(self, request, token):
        from gradellm.exports.models import DEFAULT_TTL_HOURS

        try:
            job = resolve_token(token, max_age_seconds=DEFAULT_TTL_HOURS * 3600)
        except InvalidDownloadToken as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)

        logger.info("export.downloaded", job_id=str(job.id), bytes=job.size_bytes)
        response = FileResponse(job.open_archive(), as_attachment=True, filename=job.filename)
        response["Cache-Control"] = "private, no-store"
        return response
