from __future__ import annotations

import structlog
import yaml
from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.params import bounded_int, object_body
from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.configuration import authoring, flags, services
from gradellm.configuration.defaults import deployment_config
from gradellm.configuration.diffing import as_dicts
from gradellm.configuration.resolution import (
    assignment_payload,
    modality_availability,
    resolve_config,
    run_options_for,
    source_map,
    tenant_payload,
)
from gradellm.configuration.schemas import SECTION_NAMES, field_catalogue
from gradellm.core.exceptions import ConfigurationError
from gradellm.core.requests import client_ip

logger = structlog.get_logger(__name__)

CanManage = RequirePermission("tenant.manage")


def _object(*, optional=(), **fields):
    schema = {"type": "object", "properties": fields}
    required = [key for key in fields if key not in optional]
    if required:
        schema["required"] = required
    return schema


def _array(items):
    return {"type": "array", "items": items}


def _json(**fields):
    return {"application/json": _object(**fields)}


_STR = {"type": "string"}
_BOOL = {"type": "boolean"}
_INT = {"type": "integer"}
_NUMBER = {"type": "number"}
_UUID = {"type": "string", "format": "uuid"}
_DATE = {"type": "string", "format": "date-time"}
_STRINGS = _array(_STR)
_MAP = {"type": "object", "additionalProperties": True}
_CONFIG = {
    "type": "object",
    "description": "Nested settings by section. GET config returns field constraints by dotted path.",
    "properties": {section: _MAP for section in SECTION_NAMES},
    "additionalProperties": False,
}
_ASSIGNMENT = OpenApiParameter(
    "assignment", str, description="Assignment slug. Omit for workspace settings."
)
_ISSUES = _array(_object(path=_STR, message=_STR, severity=_STR))
_VALIDATION = {"valid": _BOOL, "errors": _ISSUES, "warnings": _ISSUES}
_DIFF = _array(
    _object(
        path=_STR,
        kind={"type": "string", "enum": ["added", "removed", "changed"]},
        before={},
        after={},
    )
)
_DETAIL = _object(detail=_STR)
_REFUSED = _object(detail=_STR, errors=_ISSUES, optional=("errors",))
_SAVE = {
    201: _object(version=_INT, checksum=_STR, diff=_DIFF, warnings=_ISSUES),
    400: _REFUSED,
}
_REASON = {"type": "string", "minLength": 1, "description": "Reason for the audited change."}
_VERSION_FIELDS = {
    "version": _INT,
    "actor": _STR,
    "reason": _STR,
    "created_at": _DATE,
    "is_active": _BOOL,
    "restored_from": {**_INT, "nullable": True},
    "checksum": _STR,
}
_RUBRIC_BODY = _json(
    rubric={
        "description": "Rubric document with slug, title and criteria, as an object or YAML text.",
        "oneOf": [_MAP, _STR],
    }
)
_RUBRIC_REPORT = _object(**_VALIDATION)
_RETENTION = {
    "purge_enabled": _BOOL,
    "targets": {
        "type": "object",
        "additionalProperties": _object(
            days={**_INT, "nullable": True}, expired=_INT, cutoff=_DATE, optional=("cutoff",)
        ),
    },
}


def _assignment(request):
    slug = request.query_params.get("assignment") or object_body(request).get("assignment")
    if not slug:
        return None
    from gradellm.submissions.models import Assignment

    assignment = Assignment.objects.filter(tenant=request.tenant, slug=slug).first()
    if assignment is None:
        raise NotFound("No matching assignment in this organization.")
    return assignment


def _invalid(exc: services.ConfigurationInvalid) -> Response:
    return Response(
        {
            "detail": "the configuration was refused",
            "errors": [issue.as_dict() for issue in exc.issues],
        },
        status=status.HTTP_400_BAD_REQUEST,
    )


class ConfigurationView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Inspect effective settings, inherited values and override sources",
        parameters=[_ASSIGNMENT],
        responses={
            200: _object(
                resolved=_CONFIG,
                overrides=_CONFIG,
                assignment_overrides=_CONFIG,
                inherited=_CONFIG,
                fields={"type": "object", "additionalProperties": _MAP},
                sources={"type": "object", "additionalProperties": _STR},
                sections=_STRINGS,
                version={**_INT, "nullable": True},
                assignment={**_STR, "nullable": True},
                run_options=_MAP,
                unavailable_modalities={"type": "object", "additionalProperties": _STR},
            ),
            404: _DETAIL,
        },
    )
    def get(self, request):
        assignment = _assignment(request)
        config = resolve_config(request.tenant, assignment)
        return Response(
            {
                "resolved": config.model_dump(mode="json"),
                "overrides": tenant_payload(request.tenant),
                "assignment_overrides": assignment_payload(assignment),
                "inherited": (
                    resolve_config(request.tenant) if assignment else deployment_config()
                ).model_dump(mode="json"),
                "fields": field_catalogue(),
                "sources": source_map(request.tenant, assignment),
                "sections": list(SECTION_NAMES),
                "version": _active_version(request.tenant),
                "assignment": getattr(assignment, "slug", None),
                "run_options": run_options_for(request.tenant, assignment),
                "unavailable_modalities": {
                    modality: reason
                    for modality, reason in modality_availability(config).items()
                    if reason
                },
            }
        )

    @extend_schema(
        summary="Replace all workspace overrides and create a version",
        description="Omitted settings revert to deployment defaults. Use PATCH to keep other overrides.",
        request=_json(config=_CONFIG, reason=_REASON),
        responses=_SAVE,
    )
    def put(self, request):
        payload = object_body(request).get("config")
        if payload is None:
            return Response(
                {"detail": "send the configuration under a 'config' key"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        reason = (object_body(request).get("reason") or "").strip()
        if not reason:
            return Response(
                {"detail": "a 'reason' is required for every configuration change"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            version = services.save_configuration(
                request.tenant,
                payload,
                actor=request.user,
                reason=reason,
                ip_address=client_ip(request),
            )
        except services.ConfigurationInvalid as exc:
            return _invalid(exc)

        return Response(
            {
                "version": version.version,
                "checksum": version.checksum,
                "diff": version.diff,
                "warnings": version.notes,
            },
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        summary="Merge overrides and create a workspace version",
        description="After merging config, remove each dotted path in unset to restore inheritance.",
        request=_json(
            config=_CONFIG, reason=_REASON, unset=_STRINGS, optional=("config", "unset")
        ),
        responses=_SAVE,
    )
    def patch(self, request):
        payload = object_body(request).get("config") or {}
        reason = (object_body(request).get("reason") or "").strip()
        if not reason:
            return Response(
                {"detail": "a 'reason' is required for every configuration change"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            version = services.merge_configuration(
                request.tenant,
                payload,
                unset=object_body(request).get("unset") or [],
                actor=request.user,
                reason=reason,
                ip_address=client_ip(request),
            )
        except services.ConfigurationInvalid as exc:
            return _invalid(exc)

        return Response(
            {
                "version": version.version,
                "checksum": version.checksum,
                "diff": version.diff,
                "warnings": version.notes,
            },
            status=status.HTTP_201_CREATED,
        )


class ValidateView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Preview a replacement configuration without saving",
        description="Check valid even on HTTP 200. The assignment query parameter takes precedence over the body.",
        parameters=[_ASSIGNMENT],
        request=_json(config=_CONFIG, assignment=_STR, optional=("assignment",)),
        responses={
            200: _object(
                **_VALIDATION,
                payload=_CONFIG,
                resolved={**_CONFIG, "nullable": True},
                diff=_DIFF,
            ),
            400: _DETAIL,
            404: _DETAIL,
        },
    )
    def post(self, request):
        payload = object_body(request).get("config")
        if payload is None:
            return Response(
                {"detail": "send the configuration under a 'config' key"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        report = services.validate_change(
            request.tenant, payload, assignment=_assignment(request)
        )
        return Response(report.as_dict())


class HistoryView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="List workspace configuration versions, newest first",
        parameters=[
            OpenApiParameter("limit", int, default=50, description="Clamped to 1 through 200.")
        ],
        responses={
            200: _object(
                versions=_array(_object(**_VERSION_FIELDS, changes=_INT, summary=_STR))
            ),
            400: _object(limit=_STR),
        },
    )
    def get(self, request):
        limit = bounded_int(request.query_params.get("limit"), default=50, maximum=200)
        return Response({"versions": services.history(request.tenant, limit=limit)})


class VersionView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Read saved overrides and the changes made in this version",
        responses={
            200: _object(**_VERSION_FIELDS, payload=_CONFIG, diff=_DIFF, warnings=_ISSUES),
            404: _DETAIL,
        },
    )
    def get(self, request, version: int):
        from gradellm.configuration.models import ConfigurationVersion

        record = ConfigurationVersion.objects.filter(
            tenant=request.tenant, version=version
        ).first()
        if record is None:
            return Response(
                {"detail": f"no configuration version {version}"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "version": record.version,
                "payload": record.payload,
                "reason": record.reason,
                "actor": record.actor_label,
                "created_at": record.created_at.isoformat(),
                "is_active": record.is_active,
                "restored_from": record.restored_from,
                "diff": record.diff,
                "warnings": record.notes,
                "checksum": record.checksum,
            }
        )


class DiffView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Compare two versions of workspace overrides",
        parameters=[
            OpenApiParameter("from", int, required=True, description="Starting version."),
            OpenApiParameter(
                "to", int, description="Target version. Defaults to the active version."
            ),
        ],
        responses={200: _object(diff=_DIFF), 400: _DETAIL, 404: _DETAIL},
    )
    def get(self, request):
        try:
            from_version = int(request.query_params["from"])
        except (KeyError, ValueError):
            return Response(
                {"detail": "pass ?from=<version>, and optionally &to=<version>"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        to_raw = request.query_params.get("to")
        try:
            changes = services.diff_versions(
                request.tenant,
                from_version=from_version,
                to_version=int(to_raw) if to_raw else None,
            )
        except ConfigurationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        return Response({"diff": as_dicts(changes)})


class RollbackView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Restore a previous configuration as a new active version",
        request=_json(version=_INT, reason=_STR, optional=("reason",)),
        responses={
            201: _object(version=_INT, restored_from=_INT, diff=_DIFF),
            400: _REFUSED,
            404: _DETAIL,
        },
    )
    def post(self, request):
        try:
            version = int(object_body(request).get("version"))
        except (TypeError, ValueError):
            return Response(
                {"detail": "send the 'version' to roll back to"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            restored = services.rollback(
                request.tenant,
                version=version,
                actor=request.user,
                reason=object_body(request).get("reason", ""),
            )
        except services.ConfigurationInvalid as exc:
            return _invalid(exc)
        except ConfigurationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)

        return Response(
            {
                "version": restored.version,
                "restored_from": restored.restored_from,
                "diff": restored.diff,
            },
            status=status.HTTP_201_CREATED,
        )


class ExportView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Download workspace overrides as YAML",
        parameters=[
            OpenApiParameter(
                "resolved",
                bool,
                default=False,
                description="Include deployment defaults. Importing the result pins those defaults.",
            )
        ],
        responses={(200, "application/yaml"): _STR},
    )
    def get(self, request):
        resolved = request.query_params.get("resolved") in ("1", "true", "yes")
        text = services.export_yaml(request.tenant, resolved=resolved)
        return HttpResponse(text, content_type="application/yaml; charset=utf-8")


YAML_CONTENT_TYPES = (
    "text/yaml",
    "text/x-yaml",
    "text/plain",
    "application/yaml",
    "application/x-yaml",
)


class ImportView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Replace workspace overrides with a YAML document",
        description="Send a YAML mapping directly or supply its text in JSON. Omitted settings revert to deployment defaults.",
        request={
            **_json(yaml=_STR, reason=_STR, optional=("reason",)),
            **{media_type: _STR for media_type in YAML_CONTENT_TYPES},
        },
        responses={
            201: _object(version=_INT, diff=_DIFF),
            400: {"oneOf": [_REFUSED, _object(yaml=_STR)]},
        },
    )
    def post(self, request):
        content_type = (request.content_type or "").split(";")[0].strip().lower()
        if content_type in YAML_CONTENT_TYPES:
            text = request.body.decode("utf-8", errors="replace")
            reason = "imported from YAML"
        else:
            payload = object_body(request) if isinstance(object_body(request), dict) else {}
            text = payload.get("yaml") or ""
            reason = payload.get("reason") or "imported from YAML"

        if not isinstance(text, str):
            return Response(
                {"yaml": f"expected the document as text, got {type(text).__name__}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not text.strip():
            return Response(
                {
                    "detail": (
                        "send the document under a 'yaml' key, or post it as " "text/yaml"
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            version = services.import_yaml(
                request.tenant,
                text,
                actor=request.user,
                reason=reason,
            )
        except services.ConfigurationInvalid as exc:
            return _invalid(exc)
        return Response(
            {"version": version.version, "diff": version.diff},
            status=status.HTTP_201_CREATED,
        )


class AssignmentOverrideView(APIView):
    permission_classes = [HasTenant, CanManage]

    def _get_assignment(self, request, slug):
        from gradellm.submissions.models import Assignment

        return Assignment.objects.filter(tenant=request.tenant, slug=slug).first()

    @extend_schema(
        summary="Replace one assignment's overrides",
        description="Omitted settings inherit the workspace values.",
        request=_json(config=_CONFIG, reason=_STR, optional=("reason",)),
        responses={200: _object(assignment=_STR, payload=_CONFIG), 400: _REFUSED, 404: _DETAIL},
    )
    def put(self, request, slug: str):
        assignment = self._get_assignment(request, slug)
        if assignment is None:
            return Response(
                {"detail": f"no assignment '{slug}'"}, status=status.HTTP_404_NOT_FOUND
            )
        payload = object_body(request).get("config")
        if payload is None:
            return Response(
                {"detail": "send the override under a 'config' key"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            override = services.set_assignment_override(
                assignment,
                payload,
                actor=request.user,
                reason=object_body(request).get("reason", ""),
            )
        except services.ConfigurationInvalid as exc:
            return _invalid(exc)
        return Response({"assignment": slug, "payload": override.payload})

    @extend_schema(
        summary="Remove all overrides for this assignment",
        request=None,
        responses={200: _object(assignment=_STR, cleared=_BOOL), 404: _DETAIL},
    )
    def delete(self, request, slug: str):
        assignment = self._get_assignment(request, slug)
        if assignment is None:
            return Response(
                {"detail": f"no assignment '{slug}'"}, status=status.HTTP_404_NOT_FOUND
            )
        removed = services.clear_assignment_override(assignment, actor=request.user)
        return Response({"assignment": slug, "cleared": bool(removed)})


class FlagsView(APIView):
    permission_classes = [HasTenant, RequirePermission("tenant.manage")]

    @extend_schema(
        summary="Inspect effective workspace flags and global rollout settings",
        responses={
            200: _object(
                enabled={"type": "object", "additionalProperties": _BOOL},
                flags=_array(
                    _object(
                        key=_STR,
                        description=_STR,
                        declared_default=_BOOL,
                        stored=_BOOL,
                        default_enabled=_BOOL,
                        rollout_percentage=_INT,
                        is_killed=_BOOL,
                    )
                ),
                orphaned=_STRINGS,
            )
        },
    )
    def get(self, request):
        return Response(
            {
                "enabled": flags.enabled_flags(request.tenant),
                **flags.flag_report(),
            }
        )


class FlagView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Change a feature flag",
        description=(
            "Send enabled to override this workspace or {} to remove its override. "
            "Only superusers can change killed or rollout_percentage. Either field "
            "selects a global update and ignores enabled."
        ),
        request=_json(
            enabled=_BOOL,
            reason=_STR,
            killed=_BOOL,
            rollout_percentage={**_INT, "minimum": 0, "maximum": 100},
            optional=("enabled", "reason", "killed", "rollout_percentage"),
        ),
        responses={
            200: _object(key=_STR, enabled=_BOOL),
            400: _DETAIL,
            403: _DETAIL,
            404: _DETAIL,
        },
    )
    def post(self, request, key: str):
        from gradellm.core.registry import RegistryError

        try:
            if "killed" in object_body(request) or "rollout_percentage" in object_body(request):
                if not getattr(request.user, "is_superuser", False):
                    return Response(
                        {
                            "detail": "only superusers may change a flag's global rollout or kill switch"
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )
                if "killed" in object_body(request):
                    flags.kill(
                        key,
                        killed=bool(object_body(request)["killed"]),
                        actor_label=str(request.user),
                    )
                if "rollout_percentage" in object_body(request):
                    flags.set_rollout(
                        key,
                        int(object_body(request)["rollout_percentage"]),
                        actor_label=str(request.user),
                    )
            elif "enabled" in object_body(request):
                flags.set_tenant_override(
                    key,
                    request.tenant,
                    enabled=bool(object_body(request)["enabled"]),
                    reason=object_body(request).get("reason", ""),
                    actor=request.user,
                )
            else:
                flags.clear_tenant_override(key, request.tenant, actor=request.user)
            enabled = flags.is_enabled(key, request.tenant)
        except RegistryError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"key": key, "enabled": enabled})


class RubricValidateView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(
        operation_id="configuration_rubric_validate_retrieve",
        summary="Validate a saved rubric against effective settings",
        parameters=[_ASSIGNMENT],
        responses={200: _RUBRIC_REPORT, 404: _DETAIL},
    )
    def get(self, request, rubric_id):
        from gradellm.rubrics.models import Rubric

        rubric = Rubric.objects.filter(tenant=request.tenant, id=rubric_id).first()
        if rubric is None:
            return Response({"detail": "no such rubric"}, status=status.HTTP_404_NOT_FOUND)
        return Response(
            authoring.validate_rubric(
                rubric, tenant=request.tenant, assignment=_assignment(request)
            ).as_dict()
        )

    @extend_schema(
        operation_id="configuration_rubric_validate_create",
        summary="Validate the supplied rubric document without saving",
        description="The document in the request body is validated independently of the rubric ID in the path.",
        request=_RUBRIC_BODY,
        responses={200: _RUBRIC_REPORT, 400: _DETAIL},
    )
    def post(self, request, rubric_id=None):
        payload = object_body(request).get("rubric")
        if payload is None:
            return Response(
                {"detail": "send the rubric document under a 'rubric' key"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if isinstance(payload, str):
            try:
                payload = yaml.safe_load(payload)
            except yaml.YAMLError as exc:
                return Response(
                    {"detail": f"invalid YAML: {exc}"}, status=status.HTTP_400_BAD_REQUEST
                )
        return Response(authoring.validate_document(payload, tenant=request.tenant).as_dict())


class RubricDocumentValidateView(RubricValidateView):
    http_method_names = ["post", "head", "options"]

    @extend_schema(
        operation_id="configuration_rubric_document_validate",
        summary="Check a draft rubric for errors and warnings without saving",
        request=_RUBRIC_BODY,
        responses={200: _RUBRIC_REPORT, 400: _DETAIL},
    )
    def post(self, request, rubric_id=None):
        return super().post(request)


class RubricDryRunView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.execute")]

    @extend_schema(
        summary="Try a rubric on a sample submission",
        description=(
            "Requires run.execute. A valid rubric triggers real evaluation and may incur "
            "provider charges. The temporary run is deleted. Check executed before reading grade."
        ),
        request=_json(submission=_UUID),
        responses={
            200: {
                "oneOf": [
                    _object(
                        executed={**_BOOL, "enum": [False]},
                        validation=_RUBRIC_REPORT,
                        reason=_STR,
                    ),
                    _object(
                        executed={**_BOOL, "enum": [True]},
                        validation=_RUBRIC_REPORT,
                        criteria=_array(
                            _object(
                                criterion=_STR,
                                points=_NUMBER,
                                max_points=_NUMBER,
                                confidence=_NUMBER,
                                coverage=_NUMBER,
                                reported_modalities=_STRINGS,
                                missing_evidence=_array(
                                    _object(modality=_STR, intended_weight=_NUMBER)
                                ),
                                review_reason=_STR,
                            )
                        ),
                        missing_modalities=_STRINGS,
                        grade=_object(
                            points=_NUMBER,
                            max_points=_NUMBER,
                            confidence=_NUMBER,
                            needs_human_review=_BOOL,
                            review_reasons=_STRINGS,
                        ),
                        failed_steps=_STRINGS,
                        cost_usd=_NUMBER,
                        status=_STR,
                    ),
                ],
            },
            400: _DETAIL,
            404: _DETAIL,
        },
    )
    def post(self, request, rubric_id):
        from gradellm.rubrics.models import Rubric
        from gradellm.submissions.models import Submission

        rubric = Rubric.objects.filter(tenant=request.tenant, id=rubric_id).first()
        if rubric is None:
            return Response({"detail": "no such rubric"}, status=status.HTTP_404_NOT_FOUND)

        submission = Submission.objects.filter(
            tenant=request.tenant, id=object_body(request).get("submission")
        ).first()
        if submission is None:
            return Response(
                {"detail": "send the id of a sample 'submission' to grade"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(authoring.dry_run(rubric, submission))


class PolicyPreviewView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.read")]

    @extend_schema(
        summary="Preview the release decision, escalations and review notifications",
        description="Requires run.read. This preview does not release a grade or send notifications.",
        request=_json(run=_UUID),
        responses={
            200: _object(
                release=_BOOL,
                hold_reasons=_STRINGS,
                release_at={**_DATE, "nullable": True},
                adjustments=_array(_object(kind=_STR, points=_NUMBER, reason=_STR)),
                integrity={
                    **_object(action=_STR, similarity=_NUMBER, reason=_STR, manipulation=_BOOL),
                    "nullable": True,
                },
                escalations=_STRINGS,
                escalation_severity=_STR,
                notifications=_object(
                    event=_STR,
                    send_now=_BOOL,
                    connections=_STRINGS,
                    recipients=_STRINGS,
                    deferred_until={**_DATE, "nullable": True},
                    reason=_STR,
                ),
            ),
            400: _DETAIL,
        },
    )
    def post(self, request):
        from gradellm.configuration import policy
        from gradellm.evaluation.models import EvaluationRun

        run = EvaluationRun.objects.filter(
            tenant=request.tenant, id=object_body(request).get("run")
        ).first()
        if run is None:
            return Response(
                {"detail": "send the id of a 'run' to evaluate policy against"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        decision = policy.release_decision(run)
        severity = policy.escalation_severity(run)
        return Response(
            {
                **decision.as_dict(),
                "escalations": policy.escalation_reasons(run),
                "escalation_severity": severity,
                "notifications": policy.notification_plan(
                    request.tenant, "run.needs_review", severity=severity
                ).as_dict(),
            }
        )


class RetentionView(APIView):
    permission_classes = [HasTenant, CanManage]

    @extend_schema(
        summary="Count expired records under the workspace retention policy",
        responses={200: _object(**_RETENTION)},
    )
    def get(self, request):
        return Response(services.retention_plan(request.tenant))

    @extend_schema(
        summary="Preview or permanently delete expired records",
        description=(
            "Defaults to a dry run. Sending the JSON boolean false for dry_run permanently "
            "deletes expired records when the retention policy and purge feature flag allow it. "
            "Check refused for the reason a purge was skipped, even on HTTP 200."
        ),
        request=_json(dry_run={**_BOOL, "default": True}, optional=("dry_run",)),
        responses={
            200: _object(
                **_RETENTION,
                purged={"type": "object", "additionalProperties": _INT},
                refused=_STR,
            )
        },
    )
    def post(self, request):
        dry_run = object_body(request).get("dry_run", True)
        return Response(
            services.purge_expired(request.tenant, dry_run=bool(dry_run), actor=request.user)
        )


def _active_version(tenant) -> int | None:
    from gradellm.configuration.models import ConfigurationVersion

    record = ConfigurationVersion.objects.filter(tenant=tenant, is_active=True).first()
    return record.version if record else None
