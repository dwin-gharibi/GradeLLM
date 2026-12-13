from __future__ import annotations

import datetime as dt

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers as drf
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission, require_delegable
from gradellm.spend import aggregates, serializers, services
from gradellm.spend.models import CounterScope, SpendCounter, SpendRecord, VirtualKey
from gradellm.spend.windows import BudgetWindow, window_start

CanRead = RequirePermission("analytics.read")
CanManage = RequirePermission("tenant.manage")


def _is_owner(request) -> bool:
    membership = getattr(request, "membership", None)
    if membership is not None:
        return membership.role == "owner"
    scopes = getattr(getattr(request, "api_key", None), "scopes", []) or []
    return "*" in scopes


REPORT_WINDOWS = tuple(BudgetWindow.values)


def _moment(field: str, raw: str):
    from django.utils.dateparse import parse_date, parse_datetime

    candidate = raw.strip().replace(" 00:00", "+00:00")
    parsed = parse_datetime(candidate)
    if parsed is None:
        day = parse_date(candidate)
        parsed = (
            dt.datetime.combine(day, dt.time.min, tzinfo=dt.UTC) if day is not None else None
        )
    if parsed is None:
        raise ValidationError({field: f"expected an ISO date or timestamp (got '{raw}')"})
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, dt.UTC)
    return parsed


def _window(request) -> str:
    window = (request.query_params.get("window") or BudgetWindow.DAY).strip().lower()
    if window not in REPORT_WINDOWS:
        raise ValidationError(
            {"window": f"must be one of: {', '.join(REPORT_WINDOWS)} (got '{window}')"}
        )
    return window


def spend_by_key(tenant, keys) -> dict:
    wanted = {(key.budget_window or BudgetWindow.DAY) for key in keys}
    if not wanted:
        return {}

    starts = {window: window_start(window) for window in wanted}
    rows = SpendCounter.objects.filter(
        tenant=tenant,
        scope=CounterScope.KEY,
        window__in=list(wanted),
        window_start__in=list(starts.values()),
        subject__in=[str(key.id) for key in keys],
    )
    by_subject = {
        (row.subject, row.window): aggregates.Totals(
            cost_usd=row.cost_usd,
            calls=row.calls,
            prompt_tokens=row.prompt_tokens,
            completion_tokens=row.completion_tokens,
        )
        for row in rows
        if row.window_start == starts.get(row.window)
    }
    return {
        str(key.id): by_subject.get((str(key.id), key.budget_window or BudgetWindow.DAY))
        for key in keys
    }


class VirtualKeyViewSet(viewsets.ModelViewSet):
    queryset = VirtualKey.objects.none()
    permission_classes = [HasTenant, CanManage]
    serializer_class = serializers.VirtualKeySerializer
    filterset_fields = ("team", "budget_window")
    search_fields = ("owner", "team", "purpose")

    def get_queryset(self):
        return (
            VirtualKey.objects.filter(tenant=self.request.tenant)
            .select_related("api_key", "tenant")
            .order_by("-created_at")
        )

    def get_serializer_context(self) -> dict:
        context = {**super().get_serializer_context(), "tenant": self.request.tenant}
        keys = getattr(self, "_page_keys", None)
        if keys is not None:
            context["spend_by_key"] = spend_by_key(self.request.tenant, keys)
        return context

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        rows = page if page is not None else list(queryset)
        self._page_keys = rows
        serializer = self.get_serializer(rows, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        self._page_keys = [instance]
        return Response(self.get_serializer(instance).data)

    def create(self, request, *args, **kwargs):
        serializer = serializers.VirtualKeyCreateSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        credential = data.pop("api_key", {})

        require_delegable(request, credential.get("scopes") or [])
        name = (credential.get("name") or "").strip()
        if not name:
            raise ValidationError({"name": "a key needs a name somebody will recognise"})

        scopes = credential.get("scopes") or []
        if "*" in scopes and not _is_owner(request):
            raise PermissionDenied("only a tenant owner can issue a wildcard-scope key")

        try:
            issued = services.create_virtual_key(
                tenant=request.tenant,
                name=name,
                scopes=credential.get("scopes"),
                expires_at=credential.get("expires_at"),
                actor=request.user,
                **data,
            )
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict) from exc

        return Response(self._issued(issued), status=status.HTTP_201_CREATED)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(
            instance, data=request.data, partial=kwargs.pop("partial", False)
        )
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        credential = changes.pop("api_key", {})

        require_delegable(request, instance.api_key.scopes)
        require_delegable(request, credential.get("scopes") or [])
        if "name" in credential or "scopes" in credential:
            if (
                "scopes" in credential
                and "*" in (credential.get("scopes") or [])
                and not _is_owner(request)
            ):
                raise PermissionDenied("only a tenant owner can grant wildcard scope")
            for field in ("name", "scopes"):
                if field in credential:
                    setattr(instance.api_key, field, credential[field])
            instance.api_key.save(update_fields=["name", "scopes", "updated_at"])
        if "expires_at" in credential:
            changes["expires_at"] = credential["expires_at"]

        try:
            services.update_virtual_key(instance, actor=request.user, **changes)
        except DjangoValidationError as exc:
            raise ValidationError(exc.message_dict) from exc

        instance.refresh_from_db()
        self._page_keys = [instance]
        return Response(self.get_serializer(instance).data)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        require_delegable(request, instance.api_key.scopes)
        services.revoke_virtual_key(instance, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def rotate(self, request, pk=None):
        instance = self.get_object()
        require_delegable(request, instance.api_key.scopes)
        issued = services.rotate_virtual_key(instance, actor=request.user)
        return Response(self._issued(issued))

    def _issued(self, issued: services.IssuedKey) -> dict:
        self._page_keys = [issued.virtual_key]
        return {
            "key": self.get_serializer(issued.virtual_key).data,
            "secret": issued.secret,
            "warning": (
                "This is the only time the secret is shown. It is stored as a hash "
                "and cannot be recovered - rotate the key if it is lost."
            ),
        }


class SpendLedgerView(ListAPIView):
    queryset = SpendRecord.objects.none()
    permission_classes = [HasTenant, CanRead]
    serializer_class = serializers.SpendRecordSerializer

    def get_queryset(self):
        rows = SpendRecord.objects.filter(tenant=self.request.tenant).select_related(
            "virtual_key__api_key"
        )
        params = self.request.query_params

        if key := params.get("key"):
            rows = rows.filter(virtual_key_id=key)
        if group := params.get("model_group"):
            rows = rows.filter(model_group=group)
        if model := params.get("model"):
            rows = rows.filter(model=model)
        if judge := params.get("judge"):
            rows = rows.filter(judge=judge)
        if outcome := params.get("outcome"):
            rows = rows.filter(outcome=outcome)
        if since := params.get("since"):
            rows = rows.filter(created_at__gte=_moment("since", since))
        if until := params.get("until"):
            rows = rows.filter(created_at__lt=_moment("until", until))

        if run_id := params.get("run"):
            rows = self._for_run(rows, run_id)
        return rows

    def _for_run(self, rows, run_id: str):
        from gradellm.evaluation.models import EvaluationRun

        rows = rows.filter(run_id=run_id)
        run = EvaluationRun.objects.filter(tenant=self.request.tenant, id=run_id).first()
        if run is not None:
            rows = rows.filter(created_at__gte=run.created_at)
        return rows


WINDOW_PARAMETER = OpenApiParameter(
    "window",
    type=str,
    enum=REPORT_WINDOWS,
    default=BudgetWindow.DAY,
    description="Current UTC calendar period or total spend to date.",
)


class SpendBreakdownSerializer(drf.Serializer):
    cost_usd = drf.CharField()
    calls = drf.IntegerField()
    tokens = drf.IntegerField()


class SpendByKeySerializer(SpendBreakdownSerializer):
    key_id = drf.UUIDField(allow_null=True)
    key_name = drf.CharField()
    team = drf.CharField(allow_blank=True)


class SpendByModelGroupSerializer(SpendBreakdownSerializer):
    model_group = drf.CharField()


class SpendByJudgeSerializer(SpendBreakdownSerializer):
    judge = drf.CharField()


class SpendRefusalSerializer(drf.Serializer):
    reason = drf.CharField()
    calls = drf.IntegerField()


class SpendWindowSerializer(drf.Serializer):
    window = drf.CharField()
    window_start = drf.DateTimeField()
    window_end = drf.DateTimeField()


class SpendSummarySerializer(SpendWindowSerializer):
    total_usd = drf.CharField()
    total_calls = drf.IntegerField()
    total_tokens = drf.IntegerField()
    by_key = SpendByKeySerializer(many=True)
    by_model_group = SpendByModelGroupSerializer(many=True)
    by_judge = SpendByJudgeSerializer(many=True)
    refusals = SpendRefusalSerializer(many=True)


class SpendForecastSerializer(SpendWindowSerializer):
    elapsed_share = drf.FloatField(min_value=0, max_value=1)
    spent_usd = drf.CharField()
    calls = drf.IntegerField()
    projected_usd = drf.CharField()
    reliable = drf.BooleanField()
    basis = drf.CharField()


class ModelGroupCatalogueSerializer(drf.Serializer):
    model_groups = drf.DictField(child=drf.ListField(child=drf.CharField()))


class SpendSummaryView(APIView):
    permission_classes = [HasTenant, CanRead]

    @extend_schema(parameters=[WINDOW_PARAMETER], responses=SpendSummarySerializer)
    def get(self, request):
        return Response(services.summary(request.tenant, window=_window(request)))


class SpendForecastView(APIView):
    permission_classes = [HasTenant, CanRead]

    @extend_schema(parameters=[WINDOW_PARAMETER], responses=SpendForecastSerializer)
    def get(self, request):
        return Response(services.forecast(request.tenant, window=_window(request)))


class ModelGroupView(APIView):
    permission_classes = [HasTenant, CanRead]

    @extend_schema(responses=ModelGroupCatalogueSerializer)
    def get(self, request):
        return Response({"model_groups": serializers.catalogue()})
