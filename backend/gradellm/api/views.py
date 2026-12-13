from __future__ import annotations

import structlog
from django.db import transaction
from django.db.models import (
    Avg,
    CharField,
    Count,
    Exists,
    F,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
    UUIDField,
    Value,
)
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import (
    action,
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm import actions
from gradellm.actions import serializers as action_serializers
from gradellm.api import serializers as api_serializers
from gradellm.api.pagination import DirectoryPagination
from gradellm.api.params import bounded_int, object_body, uuid_param
from gradellm.api.permissions import HasTenant, RequireAnyPermission, RequirePermission
from gradellm.core.enums import RunStatus
from gradellm.core.exceptions import BudgetExceeded, ConfigurationError
from gradellm.core.hashing import stable_hash
from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.feedback.models import FeedbackItem, FeedbackReport
from gradellm.rubrics.models import Rubric
from gradellm.rules.models import RuleSet
from gradellm.submissions.models import Asset, Assignment, Learner, Submission
from gradellm.tenancy import quotas
from gradellm.tenancy.models import Membership
from gradellm.tenancy.resolution import has_permission as _can
from gradellm.testing.models import TestSuite

logger = structlog.get_logger(__name__)

ACTION_PERMISSIONS: dict[str, tuple[str, str]] = {
    "replay": ("run.execute", "replay evaluation runs"),
    "requeue": ("run.execute", "requeue runs"),
    "rejudge": ("run.execute", "re-run judges"),
    "cancel": ("run.execute", "cancel runs"),
    "release": ("run.override", "release grades"),
    "hold": ("run.override", "hold grades"),
    "override": ("run.override", "override scores"),
}


def _refused(exc: actions.ActionRefused) -> Response:
    return Response({"detail": exc.detail}, status=exc.status_code)


def _grading_key(request, request_id):
    if not all(_can(request, name) for name in ("run.execute", "run.read", "submission.read")):
        raise PermissionDenied("Grading retries require access to submissions and runs.")
    key = getattr(request, "api_key", None)
    actor = ("key", key.pk) if key else ("user", request.user.pk)
    return stable_hash([request.tenant.pk, actor, request_id])


class TenantScopedViewSet(viewsets.ModelViewSet):
    read_access = RequirePermission("rubric.read")
    write_access = RequirePermission("rubric.write")
    action_access = {}

    def get_permissions(self):
        default = (
            self.read_access
            if self.request.method in {"GET", "HEAD", "OPTIONS"}
            else self.write_access
        )
        permission = self.action_access.get(self.action, default)
        return [HasTenant(), permission()]

    def get_queryset(self):
        return self.queryset.filter(tenant=self.request.tenant)

    def get_serializer_context(self) -> dict:
        return {**super().get_serializer_context(), "tenant": self.request.tenant}

    def perform_create(self, serializer) -> None:
        serializer.save(tenant=self.request.tenant)


class AssignmentViewSet(TenantScopedViewSet):
    read_access = RequirePermission("rubric.read") | RequirePermission("submission.write")
    action_access = {
        "grading_options": RequirePermission("rubric.read") & RequirePermission("run.execute")
    }
    queryset = Assignment.objects.select_related("default_rubric")
    serializer_class = api_serializers.AssignmentSerializer
    filterset_fields = ("slug",)
    search_fields = ("title", "slug")

    def get_queryset(self):
        rows = super().get_queryset()
        if self.action != "list":
            return rows
        schedule = self.request.query_params.get("schedule")
        if schedule == "upcoming":
            return rows.filter(due_at__gte=timezone.now())
        if schedule == "past":
            return rows.filter(due_at__lt=timezone.now())
        if schedule == "undated":
            return rows.filter(due_at__isnull=True)
        if schedule == "unassigned":
            return rows.filter(default_rubric__isnull=True)
        return rows

    @extend_schema(
        parameters=[OpenApiParameter("rubric", OpenApiTypes.UUID, required=True)],
        responses={200: api_serializers.GradingOptionsSerializer},
    )
    @action(detail=True, methods=["get"], url_path="grading-options")
    def grading_options(self, request, pk=None):
        from gradellm.configuration.resolution import run_options_for
        from gradellm.evaluation.services import brief_revision
        from gradellm.testing.models import applicable_suites
        from gradellm.testing.selection import execution_criteria, panel_enabled, suites_enabled

        assignment = self.get_object()
        rubric_id = uuid_param(request.query_params.get("rubric"), name="rubric")
        rubric = Rubric.objects.filter(tenant=request.tenant, id=rubric_id).first()
        if rubric is None:
            raise ValidationError({"rubric": "not found in this workspace"})
        options = run_options_for(request.tenant, assignment, rubric=rubric)
        eligible = execution_criteria(rubric)
        suites = (
            applicable_suites(assignment, rubric.id)
            .annotate(
                active_cases=Count("cases", filter=Q(cases__is_active=True)),
                scored_cases=Count(
                    "cases", filter=Q(cases__is_active=True, cases__points__gt=0)
                ),
            )
            .values(
                "id",
                "slug",
                "title",
                "criterion_key",
                "active_cases",
                "scored_cases",
                "weight",
                "updated_at",
            )
        )
        rows = []
        for suite in suites:
            weighted = suite.pop("weight") > 0
            has_points = suite.pop("scored_cases") > 0
            suite["can_score"] = weighted and has_points and suite["criterion_key"] in eligible
            rows.append(suite)
        return Response(
            {
                "brief_revision": brief_revision(assignment, rubric),
                "panel": options["worker_config"]["judge.panel"]["judges"],
                "max_panel_size": options["max_panel_size"],
                "panel_enabled": panel_enabled(options),
                "tests_enabled": suites_enabled(options),
                "suites": rows,
            }
        )


class LearnerViewSet(TenantScopedViewSet):
    read_access = RequirePermission("submission.read")
    write_access = RequirePermission("submission.write") & RequirePermission("submission.read")
    queryset = Learner.objects.all()
    serializer_class = api_serializers.LearnerSerializer
    pagination_class = DirectoryPagination
    search_fields = ("display_name", "email")

    @action(detail=True, methods=["get"])
    def portfolio(self, request, pk=None):
        from gradellm.analytics.services import learner_portfolio

        return Response(learner_portfolio(self.get_object()))


class RubricViewSet(TenantScopedViewSet):
    queryset = Rubric.objects.prefetch_related("criteria__checks").annotate(
        has_runs=Exists(EvaluationRun.objects.filter(rubric_id=OuterRef("pk"))),
        has_rubric_tests=Exists(
            TestSuite.objects.filter(rubric_id=OuterRef("pk"), tenant_id=OuterRef("tenant_id"))
        ),
    )
    serializer_class = api_serializers.RubricSerializer
    filterset_fields = ("slug", "is_default")
    search_fields = ("title", "slug")

    @staticmethod
    def _require_editable(rubric) -> None:
        if rubric.is_pipeline:
            raise ValidationError({"detail": "Published pipeline versions are immutable."})
        if rubric.is_locked or rubric.runs.exists():
            raise ValidationError(
                "This rubric is locked or has been used to grade. "
                "POST to /versions to create a new version."
            )
        if Rubric.objects.filter(
            tenant_id=rubric.tenant_id, slug=rubric.slug, version__gt=rubric.version
        ).exists():
            raise ValidationError("This is a historical version. Create a new version.")

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        rubric = self.get_object()
        list(
            Assignment.objects.select_for_update(no_key=True)
            .filter(tenant=request.tenant, default_rubric=rubric)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        self.queryset = self.queryset.select_for_update()
        return super().destroy(request, *args, **kwargs)

    def perform_destroy(self, instance) -> None:
        self._require_editable(instance)
        if instance.test_suites.exists():
            raise ValidationError("Reassign or remove linked test suites before deleting.")
        super().perform_destroy(instance)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.queryset = self.queryset.select_for_update()
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer) -> None:
        self._require_editable(serializer.instance)
        serializer.save()

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def versions(self, request, pk=None):
        rubric = self.get_object()
        if rubric.is_pipeline:
            raise ValidationError({"detail": "Publish a new version in the pipeline builder."})
        Rubric.objects.select_for_update().filter(
            tenant=request.tenant, slug=rubric.slug
        ).order_by("version").first()
        self.queryset = self.queryset.select_for_update()
        rubric = self.get_object()
        overrides = api_serializers.RubricVersionOverridesSerializer(
            instance=rubric,
            data=object_body(request),
            context=self.get_serializer_context(),
        )
        overrides.is_valid(raise_exception=True)
        clone = rubric.clone_new_version(**overrides.validated_data)
        return Response(self.get_serializer(clone).data, status=status.HTTP_201_CREATED)


class RuleSetViewSet(TenantScopedViewSet):
    action_access = {"dry_run": RequirePermission("rubric.read")}
    queryset = RuleSet.objects.all()
    serializer_class = api_serializers.RuleSetSerializer
    filterset_fields = ("slug", "is_active")

    @action(detail=True, methods=["post"])
    def dry_run(self, request, pk=None):
        return self._evaluate(request, self.get_object().compiled)

    @action(detail=False, methods=["post"])
    def preview(self, request):
        source = object_body(request).get("source")
        if not isinstance(source, str) or not source.strip():
            raise ValidationError({"source": "Enter rules in YAML."})
        return self._evaluate(request, self.get_serializer().validate_source(source))

    @staticmethod
    def _evaluate(request, source):
        from gradellm.rules.engine import evaluate_rules, load_rules

        facts = object_body(request).get("facts", {})
        if not isinstance(facts, dict):
            raise ValidationError({"facts": "must be an object"})

        outcomes = evaluate_rules(load_rules(source), facts)
        return Response(
            {
                "results": [
                    {
                        "id": outcome.rule.id,
                        "applicable": outcome.applicable,
                        "passed": outcome.passed,
                        "message": (
                            (
                                outcome.rule.success_message
                                if outcome.passed
                                else outcome.rule.message
                            )
                            if outcome.applicable
                            else ""
                        ),
                        "detail": outcome.detail,
                    }
                    for outcome in outcomes
                ]
            }
        )


class SubmissionViewSet(TenantScopedViewSet):
    read_access = RequireAnyPermission("submission.read", "submission.read_own")
    write_access = RequirePermission("submission.write") & RequirePermission("submission.read")
    action_access = {"create": RequirePermission("submission.write")}

    def get_queryset(self):
        rows = super().get_queryset()
        if self.action == "list" and _can(self.request, "run.read"):
            latest = EvaluationRun.objects.filter(
                tenant=self.request.tenant, submission=OuterRef("pk")
            ).order_by("-created_at", "-id")
            status_filter = self.request.query_params.get("latest_status")
            if status_filter == "ungraded":
                rows = rows.filter(~Exists(latest)).annotate(
                    latest_status=Value(None, output_field=CharField())
                )
            elif status_filter:
                if status_filter not in RunStatus.values:
                    raise ValidationError({"latest_status": "unknown run status"})
                rows = (
                    rows.alias(_latest_status=Subquery(latest.values("status")[:1]))
                    .filter(_latest_status=status_filter)
                    .annotate(latest_status=Value(status_filter))
                )
            else:
                rows = rows.annotate(latest_status=Subquery(latest.values("status")[:1]))
        if _can(self.request, "submission.read"):
            return rows
        if self.request.user.pk is None:
            return rows.none()
        return rows.filter(learner__user=self.request.user)

    queryset = (
        Submission.objects.select_related("assignment", "learner")
        .defer("assignment__instructions", "assignment__description", "assignment__metadata")
        .prefetch_related(
            Prefetch("assets", queryset=Asset.objects.defer("text_content", "storage_key"))
        )
    )
    serializer_class = api_serializers.SubmissionSerializer
    pagination_class = DirectoryPagination
    filterset_fields = ("id", "assignment", "learner", "source")
    search_fields = (
        "learner__display_name",
        "learner__email",
        "external_ref",
        "assets__path",
        "assignment__title",
    )
    throttle_classes = [quotas.SubmissionRateThrottle, quotas.TenantRateThrottle]

    def create(self, request, *args, **kwargs):
        from gradellm.submissions.services import files_from_payload, files_from_upload

        form = request.data
        if request.FILES:
            form = {key: request.data[key] for key in request.data if key != "files"}
            import json

            for field in ("metadata", "inline_files"):
                if field in form:
                    try:
                        parsed = json.loads(form.pop(field))
                    except (ValueError, TypeError) as exc:
                        raise ValidationError({field: "Expected valid JSON."}) from exc
                    form["files" if field == "inline_files" else field] = parsed
        serializer = api_serializers.SubmissionCreateSerializer(
            data=form, context={"tenant": request.tenant}
        )
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        files = files_from_upload(request.FILES.getlist("files"))
        try:
            files.extend(files_from_payload(data.get("files") or []))
        except ConfigurationError as exc:
            raise ValidationError({"files": str(exc)}) from exc
        if not files:
            raise ValidationError(
                {"files": "Provide at least one file, as an upload or inline."}
            )

        metadata = data["metadata"]
        if {"grade_request_key", "grade_request_hash"} & metadata.keys():
            raise ValidationError({"metadata": "Reserved grading request fields."})
        if "grading_request_id" not in data:
            return self._submit(request, data, files)

        token = _grading_key(request, data["grading_request_id"])
        if data["auto_evaluate"] or data.get("external_ref"):
            raise ValidationError("Grading retries require a separate, new submission.")
        fingerprint = stable_hash(
            [
                data.get("learner_name"),
                data.get("learner_email"),
                data.get("external_learner_id"),
                data["source"],
                metadata,
                [
                    (item.path, item.data, item.metadata)
                    if item.metadata
                    else (item.path, item.data)
                    for item in files
                ],
            ]
        )
        with transaction.atomic():
            assignment = data["assignment"]
            Assignment.objects.select_for_update().only("id").get(
                tenant=request.tenant, pk=assignment.pk
            )
            prior = (
                self.get_queryset()
                .filter(assignment=assignment, metadata__grade_request_key=token)
                .first()
            )
            if prior is not None:
                if prior.metadata.get("grade_request_hash") != fingerprint:
                    raise ValidationError("This request already saved a different solution.")
                return Response({"submission": self.get_serializer(prior).data}, status=201)
            metadata.update(grade_request_key=token, grade_request_hash=fingerprint)
            return self._submit(request, data, files)

    def _submit(self, request, data, files):
        from gradellm.evaluation.services import create_run
        from gradellm.submissions.services import (
            ResubmissionRefused,
            ingest_submission,
            resolve_learner,
        )

        individual = bool(getattr(request, "membership", None)) and not _can(
            request, "submission.read"
        )
        if individual:
            with transaction.atomic():
                Membership.objects.select_for_update().get(pk=request.membership.pk)
                learner = Learner.objects.filter(
                    tenant=request.tenant, user=request.user
                ).first()
                if learner is None:
                    learner = Learner.objects.create(
                        tenant=request.tenant,
                        user=request.user,
                        display_name=request.user.get_full_name()
                        or request.user.get_username(),
                        email=request.user.email,
                    )
        else:
            learner = resolve_learner(
                tenant=request.tenant,
                display_name=data.get("learner_name", ""),
                email=data.get("learner_email", ""),
                external_id=data.get("external_learner_id", ""),
                source=data.get("source", "upload"),
            )

        run = None
        with transaction.atomic():
            try:
                submission = ingest_submission(
                    tenant=request.tenant,
                    assignment=data["assignment"],
                    files=files,
                    learner=learner,
                    source="upload" if individual else data.get("source", "upload"),
                    external_ref="" if individual else data.get("external_ref", ""),
                    metadata=data.get("metadata") or {},
                    enforce_resubmission_policy=individual,
                )
            except ResubmissionRefused as exc:
                return Response(
                    {"detail": str(exc)},
                    status=status.HTTP_429_TOO_MANY_REQUESTS
                    if exc.retry_after_s
                    else status.HTTP_409_CONFLICT,
                    headers={"Retry-After": str(exc.retry_after_s)}
                    if exc.retry_after_s
                    else {},
                )
            except ConfigurationError as exc:
                raise ValidationError({"files": str(exc)}) from exc

            payload = {"submission": self.get_serializer(submission).data}

            if data.get("auto_evaluate") and not _can(request, "run.execute"):
                payload["evaluation"] = {
                    "started": False,
                    "reason": "Grading requires run.execute.",
                }
            elif data.get("auto_evaluate"):
                rubric = None
                if data.get("rubric_slug"):
                    rubric = (
                        Rubric.objects.filter(tenant=request.tenant, slug=data["rubric_slug"])
                        .order_by("-version")
                        .first()
                    )
                try:
                    if data.get("rubric_slug") and rubric is None:
                        raise ConfigurationError(
                            "The requested rubric is unavailable in this organization."
                        )
                    run = create_run(
                        submission=submission,
                        rubric=rubric,
                        triggered_by=request.user,
                        enqueue=True,
                        api_key=getattr(request, "api_key", None),
                    )
                except (BudgetExceeded, ConfigurationError) as exc:
                    payload["evaluation"] = {"started": False, "reason": str(exc)}

        if run is not None:
            payload["evaluation"] = {
                "started": not run.awaiting_dispatch,
                "run_id": str(run.id),
                "task_id": run.celery_task_id,
                "awaiting_dispatch": run.awaiting_dispatch,
            }

        return Response(payload, status=status.HTTP_201_CREATED)


class EvaluationRunViewSet(TenantScopedViewSet):
    read_access = RequirePermission("run.read")
    write_access = RequirePermission("run.execute")
    own_or_all = RequireAnyPermission("run.read", "run.read_own")
    action_access = {
        "integrity_findings": RequirePermission("run.read")
        & RequirePermission("submission.read"),
        "desktop": RequirePermission("run.read")
        & RequirePermission("run.execute")
        & RequirePermission("submission.read"),
        "list": own_or_all,
        "retrieve": own_or_all,
        "report": own_or_all,
        "bulk": RequirePermission("run.execute") | RequirePermission("run.override"),
        **{
            action: RequirePermission(permission)
            for action, (permission, _) in ACTION_PERMISSIONS.items()
        },
    }
    queryset = EvaluationRun.objects.select_related("rubric", "submission", "grade")
    serializer_class = api_serializers.EvaluationRunSerializer
    filterset_fields = ("status", "submission", "rubric")
    search_fields = ("id", "submission__id", "status", "grade__letter")
    throttle_classes = [quotas.RunRateThrottle, quotas.TenantRateThrottle]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in {"list", "retrieve"} and _can(self.request, "submission.read"):
            queryset = queryset.annotate(
                learner_name=F("submission__learner__display_name"),
                assignment_title=F("submission__assignment__title"),
            )
            self.search_fields = (
                *self.search_fields,
                "submission__learner__display_name",
                "submission__assignment__title",
            )
        if self.action in {"list", "retrieve", "report"} and not _can(self.request, "run.read"):
            if self.request.user.pk is None:
                return queryset.none()
            queryset = queryset.filter(
                submission__learner__user=self.request.user, grade__released_at__isnull=False
            )
        if self.action == "list":
            active = self.request.query_params.get("active")
            if active is not None:
                if active.lower() not in {"true", "false", "1", "0"}:
                    raise ValidationError({"active": "Use true or false."})
                current = set(RunStatus.values) - RunStatus.terminal()
                queryset = (
                    queryset.filter(status__in=current)
                    if active.lower() in {"1", "true"}
                    else queryset.exclude(status__in=current)
                )
            return (
                queryset.select_related(None)
                .select_related("grade")
                .defer("manifest", "options", "error")
                .with_progress()
            )
        return queryset.prefetch_related("criterion_scores__criterion")

    def get_serializer_class(self):
        if self.action in {"list", "retrieve"} and not _can(self.request, "run.read"):
            return api_serializers.LearnerRunSerializer
        if self.action == "list":
            return api_serializers.EvaluationRunListSerializer
        return super().get_serializer_class()

    @extend_schema(
        request=api_serializers.RunCreateSerializer,
        responses={202: api_serializers.RunAcceptedSerializer},
    )
    def create(self, request, *args, **kwargs):
        from gradellm.evaluation.services import create_run

        serializer = api_serializers.RunCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        options = data["options"]
        if {
            "grade_request_key",
            "grade_request_hash",
            "test_suite_fingerprints",
            "reviewed_attempt",
            "reviewed_brief",
        } & options.keys():
            raise ValidationError({"options": "Reserved grading request fields."})
        if any(
            field in options and not isinstance(options[field], list)
            for field in ("workers", "exclude_workers")
        ):
            raise ValidationError({"options": "Worker selections must be lists."})
        if not _can(request, "rubric.write") and (
            "test_suite_ids" in options
            or "tests.defined" in (options.get("exclude_workers") or [])
            or (options.get("workers") and "tests.defined" not in options["workers"])
        ):
            raise PermissionDenied("Changing the test selection requires rubric.write.")
        submission = Submission.objects.filter(
            tenant=request.tenant, id=data["submission"]
        ).first()
        if submission is None:
            raise ValidationError({"submission": "not found in this tenant"})

        rubric = None
        if data.get("rubric"):
            rubric = Rubric.objects.filter(tenant=request.tenant, id=data["rubric"]).first()
            if rubric is None:
                raise ValidationError({"rubric": "not found in this tenant"})

        try:
            run = create_run(
                submission=submission,
                rubric=rubric,
                options=options,
                grading_request_key=(
                    _grading_key(request, data["grading_request_id"])
                    if "grading_request_id" in data
                    else None
                ),
                reviewed_brief=data.get("reviewed_brief"),
                reviewed_attempt=data.get("reviewed_attempt"),
                triggered_by=request.user,
                enqueue=True,
                api_key=getattr(request, "api_key", None),
            )
        except BudgetExceeded as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except ConfigurationError as exc:
            raise ValidationError({"detail": str(exc)}) from exc

        return Response(
            {"run": self.get_serializer(run).data, "task_id": run.celery_task_id},
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=False, methods=["get"], url_path="integrity-findings")
    def integrity_findings(self, request):
        params = request.query_params
        assignment = uuid_param(params.get("assignment"), name="assignment")
        limit = bounded_int(params.get("limit"), default=50, maximum=100)
        runs = list(
            EvaluationRun.objects.filter(
                tenant=request.tenant,
                submission__tenant=request.tenant,
                submission__assignment_id=assignment,
            )
            .order_by("-created_at", "-id")
            .values_list("pk", flat=True)[:limit]
        )
        evidence = (
            Evidence.objects.filter(
                tenant=request.tenant, run_id__in=runs, key__startswith="integrity."
            )
            .violations()
            .superseded_excluded()
            .order_by("created_at", "id")
            .values(
                "run_id",
                "run__submission_id",
                "run__submission__learner__display_name",
                "key",
                "severity",
                "summary",
                "confidence",
                "artifacts",
            )
        )
        findings = [
            {
                "runId": row["run_id"],
                "submissionId": row["run__submission_id"],
                "learner": row["run__submission__learner__display_name"] or "",
                "key": row["key"],
                "severity": row["severity"],
                "summary": row["summary"],
                "confidence": row["confidence"],
                "matches": row["artifacts"].get("matches") or [],
            }
            for row in evidence
        ]
        return Response({"read": len(runs), "findings": findings})

    @action(detail=True, methods=["get"])
    def plan(self, request, pk=None):
        from gradellm.evaluation.orchestrator import Orchestrator

        return Response(Orchestrator(self.get_object()).plan().summary())

    @action(detail=True, methods=["get"])
    def steps(self, request, pk=None):
        steps = self.get_object().steps.all()
        return Response(api_serializers.EvaluationStepSerializer(steps, many=True).data)

    @action(detail=True, methods=["get"])
    def evidence(self, request, pk=None):
        run = self.get_object()
        queryset = Evidence.objects.filter(run=run, tenant=request.tenant).select_related(
            "asset", "criterion", "step"
        )
        if group := request.query_params.get("group"):
            queryset = queryset.superseded_excluded().order_by("created_at", "id")
            if group == "tests":
                queryset = queryset.filter(key__startswith="tests.")
            elif group == "agents":
                queryset = queryset.filter(key__startswith="agent.")
            elif group == "judgments":
                queryset = queryset.filter(kind="judgment")
            else:
                raise ValidationError({"group": "Choose tests, agents or judgments."})
        if kind := request.query_params.get("kind"):
            queryset = queryset.filter(kind=kind)
        if criterion := request.query_params.get("criterion"):
            queryset = queryset.filter(criterion__key=criterion)
        page = self.paginate_queryset(queryset)
        serializer = api_serializers.EvidenceSerializer(
            page if page is not None else queryset, many=True
        )
        response = (
            self.get_paginated_response(serializer.data)
            if page is not None
            else Response(serializer.data)
        )
        if group == "agents" and page is not None and not run.is_terminal:
            from contextlib import suppress

            from django.core.cache import cache

            with suppress(Exception):
                response.data["screen"] = cache.get(
                    f"agent-frame:{request.tenant.slug}:{run.id}"
                )
        response["Cache-Control"] = "no-store"
        return response

    @action(detail=True, methods=["get", "post"])
    def desktop(self, request, pk=None):
        from gradellm.sandbox.sessions import desktop_request

        return desktop_request(request, self.get_object())

    @action(detail=False, methods=["get"], url_path="evidence-keys")
    def evidence_keys(self, request):
        term = request.query_params.get("search", "").strip()
        if not term:
            return Response([])
        if len(term) > 255:
            raise ValidationError({"search": "Search terms may contain up to 255 characters."})
        evidence = Evidence.objects.filter(
            tenant=request.tenant, run__tenant=request.tenant, superseded_by__isnull=True
        )
        latest = evidence.filter(key=OuterRef("key")).order_by("-created_at", "-pk")
        rows = (
            evidence.filter(key__icontains=term)
            .values("key")
            .annotate(
                occurrences=Count("pk"),
                latest_run=Subquery(latest.values("run_id")[:1], output_field=UUIDField()),
            )
            .order_by("-occurrences", "key")[:20]
        )
        return Response(list(rows))

    @action(detail=True, methods=["get"])
    def timeline(self, request, pk=None):
        from gradellm.feedback.generator import evidence_timeline

        return Response(evidence_timeline(self.get_object()))

    @action(detail=True, methods=["get"])
    def report(self, request, pk=None):
        run = self.get_object()
        report = FeedbackReport.objects.filter(run=run).first()
        own_only = not _can(request, "run.read")
        if report is None or (own_only and report.released_at is None):
            return Response(
                {"detail": "No report is available for this run."},
                status=status.HTTP_404_NOT_FOUND,
            )
        items = FeedbackItem.objects.filter(run=run).select_related("criterion")
        data = api_serializers.FeedbackReportSerializer(report).data
        data["items"] = api_serializers.FeedbackItemSerializer(items, many=True).data
        if own_only:
            from gradellm.configuration.policy import config_for

            config = config_for(run)
            body = dict(data["body"])
            body["review_reasons"] = []
            body["adjustments"] = api_serializers.learner_adjustments(body.get("adjustments"))
            body["criteria"] = [
                {k: v for k, v in row.items() if k not in {"review_reason", "breakdown"}}
                for row in body.get("criteria", [])
            ]
            for section in ("strengths", "weaknesses", "suggestions", "notes"):
                if body.get(section):
                    body[section] = api_serializers.learner_feedback_items(
                        body[section], config
                    )
            data["body"] = body
            data["items"] = api_serializers.learner_feedback_items(data["items"], config)
        return Response(data)

    @action(detail=True, methods=["get"], url_path="judge-arena")
    def judge_arena(self, request, pk=None):
        from gradellm.scoring.calibration import agreement_statistics

        return Response(agreement_statistics(self.get_object()))

    @action(detail=True, methods=["post"])
    def requeue(self, request, pk=None):
        run = self.get_object()
        self._require(request, "requeue")

        data = self._validated(action_serializers.RequeueSerializer, request.data)
        try:
            fresh = actions.requeue(
                run=run,
                actor=request.user,
                bust_cache=data["bust_cache"],
                reason=data["reason"],
            )
        except actions.ActionRefused as exc:
            return _refused(exc)
        return Response(
            {"run": self.get_serializer(fresh).data, "requeued_from": str(run.id)},
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=["post"])
    def rejudge(self, request, pk=None):
        run = self.get_object()
        self._require(request, "rejudge")

        data = self._validated(action_serializers.RejudgeSerializer, request.data)
        try:
            outcome = actions.rejudge(
                run=run,
                actor=request.user,
                judges=data["judges"],
                criteria=data["criteria"],
                stance=data["stance"],
                reason=data["reason"],
            )
        except actions.ActionRefused as exc:
            return _refused(exc)
        return Response(
            {
                "run": self.get_serializer(outcome.run).data,
                "judges": outcome.judges,
                "criteria": outcome.criteria,
                "skipped_criteria": outcome.skipped,
                "superseded_evidence": outcome.superseded,
                "points_before": outcome.points_before,
                "points_after": outcome.points_after,
                "unreleased": outcome.unreleased,
            }
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        run = self.get_object()
        self._require(request, "cancel")

        data = self._validated(action_serializers.CancelSerializer, request.data)
        try:
            outcome = actions.cancel(run=run, actor=request.user, reason=data["reason"])
        except actions.ActionRefused as exc:
            return _refused(exc)
        return Response(
            {
                "run": self.get_serializer(outcome.run).data,
                "stopped": outcome.stopped,
                "task_revoked": outcome.revoked,
                "detail": outcome.detail,
            }
        )

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        run = self.get_object()
        self._require(request, "release")

        data = self._validated(action_serializers.ReasonSerializer, request.data)
        try:
            grade = actions.release(run=run, actor=request.user, reason=data["reason"])
        except actions.ActionRefused as exc:
            return _refused(exc)
        run.refresh_from_db()
        return Response(
            {
                "run": self.get_serializer(run).data,
                "grade": api_serializers.GradeSerializer(grade).data,
                "released_at": grade.released_at.isoformat(),
            }
        )

    @action(detail=True, methods=["post"])
    def hold(self, request, pk=None):
        run = self.get_object()
        self._require(request, "hold")

        data = self._validated(action_serializers.ReasonSerializer, request.data)
        try:
            grade = actions.hold(run=run, actor=request.user, reason=data["reason"])
        except actions.ActionRefused as exc:
            return _refused(exc)
        run.refresh_from_db()
        return Response(
            {
                "run": self.get_serializer(run).data,
                "grade": api_serializers.GradeSerializer(grade).data,
            }
        )

    @action(detail=True, methods=["post"])
    def override(self, request, pk=None):
        run = self.get_object()
        self._require(request, "override")

        data = self._validated(action_serializers.OverrideSerializer, request.data)
        try:
            record = actions.override(
                run=run,
                actor=request.user,
                criterion_key=data["criterion"],
                points=data["points"],
                reason=data["reason"],
                use_for_calibration=data["use_for_calibration"],
            )
        except actions.ActionRefused as exc:
            return _refused(exc)

        run.refresh_from_db()
        return Response(
            {
                "run": self.get_serializer(run).data,
                "override": api_serializers.ScoreOverrideSerializer(record).data,
                "grade": api_serializers.GradeSerializer(run.grade).data,
            }
        )

    @action(detail=True, methods=["get"])
    def estimate(self, request, pk=None):
        run = self.get_object()
        data = self._validated(action_serializers.EstimateSerializer, request.query_params)
        try:
            result = actions.estimate(
                run=run,
                action=data["action"],
                judges=data["judges"],
                criteria=data["criteria"],
            )
        except actions.ActionRefused as exc:
            return _refused(exc)
        return Response(result.as_dict())

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        data = self._validated(action_serializers.BulkSerializer, request.data)
        if data["action"] in ACTION_PERMISSIONS:
            self._require(request, data["action"])

        try:
            outcomes = actions.bulk_apply(
                tenant=request.tenant,
                actor=request.user,
                action=data["action"],
                run_ids=data["run_ids"],
                params=data["params"],
            )
        except actions.ActionRefused as exc:
            return _refused(exc)

        return Response(
            {
                "action": data["action"],
                "requested": len(data["run_ids"]),
                "applied": sum(1 for outcome in outcomes if outcome.ok),
                "results": [
                    {
                        "run_id": outcome.run_id,
                        "ok": outcome.ok,
                        "status": outcome.status,
                        "detail": outcome.detail,
                        "run": (
                            api_serializers.EvaluationRunListSerializer(outcome.run).data
                            if outcome.run is not None
                            else None
                        ),
                    }
                    for outcome in outcomes
                ],
            }
        )

    @staticmethod
    def _require(request, action_name: str) -> None:
        permission, description = ACTION_PERMISSIONS[action_name]
        if not _can(request, permission):
            raise PermissionDenied(f"You do not have permission to {description}.")

    @staticmethod
    def _validated(serializer_class, data) -> dict:
        serializer = serializer_class(data=data)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    @action(detail=True, methods=["post"])
    def replay(self, request, pk=None):
        from gradellm.evaluation.services import replay_run

        try:
            replay = replay_run(
                self.get_object(),
                triggered_by=request.user,
                enqueue=True,
                api_key=getattr(request, "api_key", None),
            )
        except BudgetExceeded as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except ConfigurationError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        return Response(
            {"run": self.get_serializer(replay).data, "task_id": replay.celery_task_id},
            status=status.HTTP_202_ACCEPTED,
        )


class ReviewQueueEntrySerializer(serializers.Serializer):
    run_id = serializers.UUIDField()
    submission_id = serializers.UUIDField()
    learner = serializers.CharField()
    rubric = serializers.CharField(help_text="Rubric slug and version, joined by @.")
    points = serializers.FloatField()
    max_points = serializers.FloatField()
    confidence = serializers.FloatField()
    reasons = serializers.ListField(child=serializers.CharField())
    created_at = serializers.DateTimeField()


class ReviewQueueView(APIView):
    permission_classes = [HasTenant, RequirePermission("run.read")]

    @extend_schema(
        operation_id="v1_review_queue_retrieve",
        description="Up to 200 unreleased runs awaiting review, lowest confidence first.",
        responses=ReviewQueueEntrySerializer(many=True),
    )
    def get(self, request):
        runs = (
            EvaluationRun.objects.filter(
                tenant=request.tenant,
                grade__needs_human_review=True,
                grade__released_at__isnull=True,
            )
            .select_related("grade", "submission__learner", "rubric")
            .order_by("grade__confidence")[:200]
        )
        return Response(
            [
                {
                    "run_id": str(run.id),
                    "submission_id": str(run.submission_id),
                    "learner": str(run.submission.learner or "anonymous"),
                    "rubric": f"{run.rubric.slug}@{run.rubric.version}",
                    "points": run.grade.total_points,
                    "max_points": run.grade.max_points,
                    "confidence": run.grade.confidence,
                    "reasons": run.grade.review_reasons,
                    "created_at": run.created_at.isoformat(),
                }
                for run in runs
            ]
        )


class ScoreBucketSerializer(serializers.Serializer):
    lower = serializers.FloatField()
    upper = serializers.FloatField()
    label = serializers.CharField()
    count = serializers.IntegerField()


class GradeSummarySerializer(serializers.Serializer):
    graded = serializers.IntegerField()
    mean_percentage = serializers.FloatField(allow_null=True)
    median_percentage = serializers.FloatField(allow_null=True)
    pass_rate = serializers.FloatField(allow_null=True)
    grade_distribution = serializers.DictField(child=serializers.IntegerField())
    score_histogram = ScoreBucketSerializer(many=True)


class DailyActivitySerializer(serializers.Serializer):
    date = serializers.DateField()
    runs = serializers.IntegerField()
    cost_usd = serializers.FloatField()
    mean_confidence = serializers.FloatField(allow_null=True)
    escalated = serializers.IntegerField()


class TenantOverviewSerializer(GradeSummarySerializer):
    runs = serializers.IntegerField()
    review_rate = serializers.FloatField(allow_null=True)
    mean_confidence = serializers.FloatField(allow_null=True)
    automation_rate = serializers.FloatField(allow_null=True)
    daily = DailyActivitySerializer(many=True)


class CriterionAnalyticsSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    title = serializers.CharField()
    n = serializers.IntegerField()
    mean = serializers.FloatField(help_text="Mean fraction of available criterion points.")
    median = serializers.FloatField()
    stddev = serializers.FloatField()
    min = serializers.FloatField()
    max = serializers.FloatField()
    mean_confidence = serializers.FloatField()
    mean_disagreement = serializers.FloatField()
    review_rate = serializers.FloatField()


class HardestCriterionSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    title = serializers.CharField()
    mean_ratio = serializers.FloatField()
    submissions = serializers.IntegerField()


class CommonMistakeSerializer(serializers.Serializer):
    key = serializers.CharField()
    count = serializers.IntegerField()
    affected_share = serializers.FloatField()
    example = serializers.CharField()
    severity = serializers.CharField()


class AssignmentAnalyticsSerializer(GradeSummarySerializer):
    assignment = serializers.CharField(help_text="Assignment slug.")
    title = serializers.CharField()
    submissions = serializers.IntegerField()
    stddev_percentage = serializers.FloatField()
    criteria = CriterionAnalyticsSerializer(many=True)
    hardest_criteria = HardestCriterionSerializer(many=True)
    most_contested_criteria = serializers.ListField(child=serializers.CharField())
    common_mistakes = CommonMistakeSerializer(many=True)


class AnalyticsView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    @extend_schema(
        description=(
            "Workspace grade distribution and 30 days of activity. Supply an assignment "
            "UUID to get its grade distribution, criterion statistics and common mistakes."
        ),
        parameters=[OpenApiParameter("assignment", OpenApiTypes.UUID)],
        responses={
            200: PolymorphicProxySerializer(
                component_name="AnalyticsOverview",
                serializers=[TenantOverviewSerializer, AssignmentAnalyticsSerializer],
                resource_type_field_name=None,
            ),
            400: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        from gradellm.analytics.overview import cached_tenant_overview
        from gradellm.analytics.services import assignment_analytics

        assignment_id = request.query_params.get("assignment")
        if assignment_id:
            assignment = Assignment.objects.filter(
                tenant=request.tenant, id=uuid_param(assignment_id, name="assignment")
            ).first()
            if assignment is None:
                raise ValidationError({"assignment": "not found"})
            return Response(assignment_analytics(assignment))
        return Response(cached_tenant_overview(request.tenant))


def _console_preferences(tenant):
    from gradellm.configuration.resolution import resolve_config

    return resolve_config(tenant).console.model_dump(mode="json")


class AccessibleTenantSerializer(serializers.Serializer):
    slug = serializers.CharField()
    name = serializers.CharField()
    role = serializers.CharField()


class ConsolePreferencesSerializer(serializers.Serializer):
    workspace_title = serializers.CharField(required=False)
    accent = serializers.CharField(required=False)
    density = serializers.CharField(required=False)
    dashboard_refresh_seconds = serializers.IntegerField(required=False)
    runs_per_page = serializers.IntegerField(required=False)
    show_dashboard_chart = serializers.BooleanField(required=False)
    show_dashboard_activity = serializers.BooleanField(required=False)


class CallerIdentitySerializer(serializers.Serializer):
    kind = serializers.CharField(help_text="user or service_account")
    name = serializers.CharField()
    tenants = AccessibleTenantSerializer(many=True)
    active_tenant = serializers.CharField(allow_null=True)
    console = ConsolePreferencesSerializer(help_text="Empty until a workspace is selected.")
    scopes = serializers.ListField(child=serializers.CharField())
    permissions = serializers.ListField(child=serializers.CharField())


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "X-Tenant",
                location=OpenApiParameter.HEADER,
                description="Select a workspace slug if you belong to multiple workspaces.",
            )
        ],
        responses=CallerIdentitySerializer,
    )
    def get(self, request):
        from gradellm.tenancy.models import Membership

        user = request.user
        service_account = getattr(user, "api_key", None)

        if service_account is not None:
            tenant = service_account.tenant
            return Response(
                {
                    "kind": "service_account",
                    "name": user.username,
                    "tenants": [{"slug": tenant.slug, "name": tenant.name, "role": "service"}],
                    "active_tenant": tenant.slug,
                    "console": _console_preferences(tenant),
                    "scopes": service_account.scopes or [],
                    "permissions": service_account.scopes or [],
                }
            )

        memberships = (
            Membership.objects.filter(user=user, tenant__is_active=True)
            .select_related("tenant")
            .order_by("tenant__name")
        )
        tenants = [
            {"slug": m.tenant.slug, "name": m.tenant.name, "role": m.role} for m in memberships
        ]
        selected = next(
            (
                entry["slug"]
                for entry in tenants
                if entry["slug"] == request.headers.get("X-Tenant")
            ),
            None,
        )
        active = tenants[0]["slug"] if len(tenants) == 1 else selected
        membership = next((m for m in memberships if m.tenant.slug == active), None)
        return Response(
            {
                "kind": "user",
                "name": user.get_username(),
                "tenants": tenants,
                "active_tenant": active,
                "console": _console_preferences(membership.tenant) if membership else {},
                "permissions": sorted(membership.permissions) if membership else [],
                "scopes": [],
            }
        )


class JudgeReliabilityEntrySerializer(serializers.Serializer):
    judge = serializers.CharField()
    model = serializers.CharField()
    criterion = serializers.CharField(help_text="Criterion key or * for all criteria.")
    samples = serializers.IntegerField()
    reliability = serializers.FloatField()
    bias = serializers.FloatField()
    tendency = serializers.ChoiceField(choices=("generous", "harsh", "calibrated"))
    mean_absolute_error = serializers.FloatField()


class JudgeReliabilityView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    @extend_schema(
        operation_id="v1_analytics_judges_retrieve",
        responses=JudgeReliabilityEntrySerializer(many=True),
    )
    def get(self, request):
        from gradellm.analytics.services import judge_reliability_report

        return Response(judge_reliability_report(request.tenant))


class WorkerCapabilitySerializer(serializers.Serializer):
    name = serializers.CharField()
    version = serializers.CharField()
    scope = serializers.CharField()
    accepts = serializers.ListField(child=serializers.CharField())
    depends_on = serializers.ListField(child=serializers.CharField())
    costs_money = serializers.BooleanField()


class JudgeCapabilitySerializer(serializers.Serializer):
    name = serializers.CharField()
    model = serializers.CharField()
    version = serializers.CharField()
    available = serializers.BooleanField()


class MediaCapabilitySerializer(serializers.Serializer):
    name = serializers.CharField()
    version = serializers.CharField()
    languages = serializers.ListField(child=serializers.CharField())
    available = serializers.BooleanField()
    reason = serializers.CharField(required=False, help_text="Authenticated callers only.")
    handwriting = serializers.BooleanField()
    priority = serializers.IntegerField()
    costs_money = serializers.BooleanField()


class ConnectorCapabilitySerializer(serializers.Serializer):
    name = serializers.CharField()
    title = serializers.CharField()
    version = serializers.CharField()
    is_source = serializers.BooleanField()
    is_sink = serializers.BooleanField()
    events = serializers.ListField(child=serializers.CharField())
    required_config = serializers.ListField(child=serializers.CharField())
    supports_webhook = serializers.BooleanField()
    secret_config = serializers.ListField(child=serializers.CharField())
    required_credentials = serializers.ListField(child=serializers.CharField())


class CapabilitiesSerializer(serializers.Serializer):
    workers = WorkerCapabilitySerializer(many=True)
    judges = JudgeCapabilitySerializer(many=True)
    ocr = MediaCapabilitySerializer(many=True)
    stt = MediaCapabilitySerializer(many=True)
    tts = MediaCapabilitySerializer(many=True)
    connectors = ConnectorCapabilitySerializer(many=True)
    rule_operators = serializers.ListField(child=serializers.CharField())


class CapabilitiesView(APIView):
    permission_classes = [AllowAny]

    @staticmethod
    def _without_operational_detail(payload: dict) -> dict:
        redacted = dict(payload)
        for section in ("ocr", "stt", "tts"):
            entries = redacted.get(section)
            if not isinstance(entries, list):
                continue
            redacted[section] = [
                {key: value for key, value in entry.items() if key != "reason"}
                if isinstance(entry, dict)
                else entry
                for entry in entries
            ]
        return redacted

    @extend_schema(responses=CapabilitiesSerializer)
    def get(self, request):
        from gradellm.integrations.registry import available_connectors
        from gradellm.judges.base import judge_available, judge_registry
        from gradellm.media.base import (
            ocr_registry,
            provider_report,
            stt_registry,
            tts_registry,
        )
        from gradellm.rules.engine import OPERATORS
        from gradellm.workers.base import worker_registry

        payload = {
            "workers": [
                {
                    "name": worker.name,
                    "version": worker.version,
                    "scope": worker.scope,
                    "accepts": list(worker.accepts),
                    "depends_on": list(worker.depends_on),
                    "costs_money": worker.costs_money,
                }
                for worker in sorted(worker_registry.all(), key=lambda w: w.name)
            ],
            "judges": [
                {
                    "name": judge.name,
                    "model": judge.model,
                    "version": judge.version,
                    "available": judge_available(judge),
                }
                for judge in judge_registry.all()
            ],
            "ocr": provider_report(ocr_registry),
            "stt": provider_report(stt_registry),
            "tts": provider_report(tts_registry),
            "connectors": available_connectors(),
            "rule_operators": OPERATORS.names(),
        }

        if not request.user or not request.user.is_authenticated:
            return Response(self._without_operational_detail(payload))
        return Response(payload)


class MetricsDeniedSerializer(serializers.Serializer):
    detail = serializers.CharField()


@extend_schema(
    description=(
        "Prometheus text exposition. Scrape from an allowed network or send the "
        "deployment's metrics bearer token in the Authorization header."
    ),
    responses={(200, "text/plain"): OpenApiTypes.STR, 403: MetricsDeniedSerializer},
)
@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
def metrics_view(request):
    from django.http import HttpResponse
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

    from gradellm.core.requests import metrics_allowed
    from gradellm.observability import metrics as obs_metrics

    if not metrics_allowed(request):
        return Response(
            {
                "detail": (
                    "Metrics are served to the addresses in "
                    "GRADELLM_METRICS_NETWORKS, or to a caller holding "
                    "GRADELLM_METRICS_TOKEN."
                )
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    obs_metrics.observe_queue_depths()
    return HttpResponse(
        generate_latest(obs_metrics.build_registry()), content_type=CONTENT_TYPE_LATEST
    )


@extend_schema(
    description="Check process liveness without contacting external dependencies.",
    responses={
        200: {
            "type": "object",
            "required": ["status"],
            "properties": {"status": {"type": "string", "enum": ["ok"]}},
        }
    },
)
@api_view(["GET"])
@permission_classes([AllowAny])
def liveness(request):
    return Response({"status": "ok"})


def _broker_check() -> str:
    from kombu import Connection

    from config.celery import app

    try:
        with Connection(app.conf.broker_url, connect_timeout=2) as connection:
            connection.ensure_connection(max_retries=0, timeout=2)
    except Exception as exc:
        return f"error: {type(exc).__name__}: {exc}"
    return "ok"


STORAGE_PROBE_INTERVAL_S = 60


def _storage_check() -> str:
    import uuid

    from django.core.cache import cache
    from django.core.files.base import ContentFile
    from django.core.files.storage import default_storage

    try:
        cached = cache.get("gradellm:health:storage")
    except Exception:
        cached = None
    if cached:
        return cached

    key = f"health/{uuid.uuid4().hex}"
    try:
        default_storage.save(key, ContentFile(b"1"))
    except Exception as exc:
        return f"error: {type(exc).__name__}: {exc}"
    try:
        with default_storage.open(key, "rb") as handle:
            readback = handle.read()
    except Exception as exc:
        return f"error: written but not readable: {type(exc).__name__}: {exc}"
    finally:
        try:
            default_storage.delete(key)
        except Exception:
            pass
    result = "ok" if readback == b"1" else "error: readback did not match"
    try:
        cache.set("gradellm:health:storage", result, timeout=STORAGE_PROBE_INTERVAL_S)
    except Exception:
        pass
    return result


class DependencyChecksSerializer(serializers.Serializer):
    database = serializers.CharField()
    cache = serializers.CharField()
    broker = serializers.CharField(required=False)
    storage = serializers.CharField(required=False)


class DependencyReportSerializer(serializers.Serializer):
    status = serializers.CharField(help_text="ok, degraded or unavailable")
    checks = DependencyChecksSerializer()


@extend_schema(
    description=(
        "Check database and cache. A failed database check returns 503. "
        "A cache failure alone returns 200 with degraded status."
    ),
    responses={200: DependencyReportSerializer, 503: DependencyReportSerializer},
)
@api_view(["GET"])
@permission_classes([AllowAny])
def readiness(request):
    return _dependency_report(full=False)


@extend_schema(
    description=(
        "Check database, cache, broker and storage. Only a failed database check returns "
        "503. Other failures return 200 with degraded status."
    ),
    responses={200: DependencyReportSerializer, 503: DependencyReportSerializer},
)
@api_view(["GET"])
@permission_classes([AllowAny])
def health(request):
    return _dependency_report(full=True)


GATING_CHECKS = ("database",)


def _dependency_report(*, full: bool = True) -> Response:
    from django.core.cache import cache
    from django.db import connection

    checks: dict[str, str] = {}

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"error: {exc}"

    try:
        cache.set("gradellm:health", "1", timeout=30)
        checks["cache"] = (
            "ok" if cache.get("gradellm:health") == "1" else "error: readback failed"
        )
    except Exception as exc:
        checks["cache"] = f"error: {exc}"

    if full:
        checks["broker"] = _broker_check()
        checks["storage"] = _storage_check()

    serving = all(checks.get(name, "ok") == "ok" for name in GATING_CHECKS)
    healthy = all(value == "ok" for value in checks.values())
    return Response(
        {
            "status": "ok" if healthy else ("degraded" if serving else "unavailable"),
            "checks": checks,
        },
        status=status.HTTP_200_OK if serving else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class WorkspaceStatsSerializer(serializers.Serializer):
    submissions = serializers.IntegerField()
    runs = serializers.IntegerField()
    runs_by_status = serializers.DictField(child=serializers.IntegerField())
    awaiting_review = serializers.IntegerField()
    mean_confidence = serializers.FloatField(allow_null=True)
    mean_score_pct = serializers.FloatField(allow_null=True)
    assignments = serializers.IntegerField()
    rubrics = serializers.IntegerField()
    learners = serializers.IntegerField()
    flagged_integrity = serializers.IntegerField(
        help_text="Distinct runs with an integrity violation."
    )


@extend_schema(responses=WorkspaceStatsSerializer)
@api_view(["GET"])
@permission_classes([HasTenant, RequirePermission("analytics.read")])
def stats(request):
    runs = EvaluationRun.objects.filter(tenant=request.tenant)
    by_status = dict(runs.values_list("status").annotate(n=Count("status")))
    grade_summary = runs.filter(grade__isnull=False).aggregate(
        awaiting_review=Count("grade", filter=Q(grade__needs_human_review=True)),
        mean_confidence=Avg("grade__confidence"),
        mean_score_pct=Avg("grade__percentage"),
    )
    return Response(
        {
            "submissions": Submission.objects.filter(tenant=request.tenant).count(),
            "runs": sum(by_status.values()),
            "runs_by_status": by_status,
            **grade_summary,
            "assignments": Assignment.objects.filter(tenant=request.tenant).count(),
            "rubrics": Rubric.objects.filter(tenant=request.tenant).count(),
            "learners": Learner.objects.filter(tenant=request.tenant).count(),
            "flagged_integrity": Evidence.objects.filter(
                tenant=request.tenant, key__startswith="integrity.", kind="violation"
            )
            .values("run")
            .distinct()
            .count(),
        }
    )
