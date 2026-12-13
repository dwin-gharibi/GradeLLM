from __future__ import annotations

import shlex

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.tenancy.services import record_audit
from gradellm.testing.models import (
    MAX_CASE_TIMEOUT_S,
    MAX_SUITE_TIMEOUT_S,
    Expectation,
    Runtime,
    TestCase,
    TestSuite,
)


def _model_clean(instance) -> None:
    try:
        instance.clean()
    except DjangoValidationError as exc:
        raise serializers.ValidationError(exc.messages) from exc


class TestCaseSerializer(serializers.ModelSerializer):
    __test__ = False

    class Meta:
        model = TestCase
        fields = (
            "id",
            "key",
            "title",
            "command",
            "stdin",
            "expectation",
            "expected",
            "expected_exit_code",
            "timeout_s",
            "points",
            "is_blocking",
            "hidden",
            "is_active",
            "order",
        )
        read_only_fields = ("id",)

    def validate_timeout_s(self, value: int) -> int:
        if value > MAX_CASE_TIMEOUT_S:
            raise serializers.ValidationError(
                f"{MAX_CASE_TIMEOUT_S}s is the ceiling for one case. A case that needs "
                "longer is a suite, not a case."
            )
        return value

    def validate_command(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError("a case needs a command to run")
        try:
            shlex.split(value)
        except ValueError as exc:
            raise serializers.ValidationError(
                f"the command does not parse as a shell command: {exc}"
            ) from exc
        return value

    def validate(self, attrs: dict) -> dict:
        instance = TestCase(**{**_instance_dict(self.instance), **attrs})
        instance.suite_id = getattr(self.instance, "suite_id", None) or 0
        _model_clean(instance)
        return attrs


def _instance_dict(instance) -> dict:
    if instance is None:
        return {}
    return {
        field.name: getattr(instance, field.name)
        for field in instance._meta.fields
        if field.name not in {"id", "suite", "tenant", "created_at", "updated_at"}
    }


class TestSuiteSerializer(serializers.ModelSerializer):
    __test__ = False

    cases = TestCaseSerializer(many=True, required=False)
    total_points = serializers.FloatField(read_only=True)
    case_count = serializers.SerializerMethodField()

    class Meta:
        model = TestSuite
        fields = (
            "id",
            "assignment",
            "rubric",
            "slug",
            "title",
            "description",
            "runtime",
            "setup_command",
            "working_directory",
            "environment",
            "timeout_s",
            "criterion_key",
            "weight",
            "stop_on_failure",
            "is_active",
            "cases",
            "case_count",
            "total_points",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "case_count", "total_points", "created_at", "updated_at")

    def get_case_count(self, suite: TestSuite) -> int:
        return suite.cases.count()

    def validate_timeout_s(self, value: int) -> int:
        if value > MAX_SUITE_TIMEOUT_S:
            raise serializers.ValidationError(
                f"{MAX_SUITE_TIMEOUT_S}s is the ceiling. A suite that runs longer than "
                "half an hour holds a sandbox open for every submission in the cohort."
            )
        return value

    def validate_environment(self, value) -> dict:
        if not isinstance(value, dict):
            raise serializers.ValidationError("environment must be an object")
        for key in value:
            if not str(key).strip():
                raise serializers.ValidationError("environment names cannot be blank")
        return value

    def validate(self, attrs: dict) -> dict:
        assignment = attrs.get("assignment", getattr(self.instance, "assignment", None))
        rubric = attrs.get("rubric", getattr(self.instance, "rubric", None))
        tenant = self.context.get("tenant") or getattr(
            self.context.get("request"), "tenant", None
        )
        if tenant is not None:
            if assignment is not None and assignment.tenant_id != tenant.id:
                raise serializers.ValidationError(
                    {"assignment": "assignment does not belong to this tenant"}
                )
            if rubric is not None and rubric.tenant_id != tenant.id:
                raise serializers.ValidationError(
                    {"rubric": "rubric does not belong to this tenant"}
                )
        if assignment is None and rubric is None:
            raise serializers.ValidationError(
                {
                    "assignment": (
                        "name an assignment or a rubric. A suite attached to neither is "
                        "never reached by a run."
                    )
                }
            )

        cases = attrs.get("cases")
        if cases is not None:
            keys = [case["key"] for case in cases]
            duplicates = {key for key in keys if keys.count(key) > 1}
            if duplicates:
                raise serializers.ValidationError(
                    {"cases": f"duplicate case key(s): {', '.join(sorted(duplicates))}"}
                )
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict) -> TestSuite:
        cases = validated_data.pop("cases", [])
        suite = TestSuite.objects.create(**validated_data)
        self._write_cases(suite, cases)
        return suite

    @transaction.atomic
    def update(self, instance: TestSuite, validated_data: dict) -> TestSuite:
        cases = validated_data.pop("cases", None)
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        if cases is not None:
            instance.cases.all().delete()
            self._write_cases(instance, cases)
        return instance

    def _write_cases(self, suite: TestSuite, cases: list[dict]) -> None:
        for order, case in enumerate(cases):
            payload = {**case}
            payload.setdefault("order", order)
            TestCase.objects.create(tenant=suite.tenant, suite=suite, **payload)


class TestSuiteViewSet(viewsets.ModelViewSet):
    __test__ = False

    queryset = TestSuite.objects.none()
    serializer_class = TestSuiteSerializer
    permission_classes = [HasTenant, RequirePermission("rubric.read")]
    filterset_fields = ["is_active", "assignment", "rubric", "runtime"]
    search_fields = ["slug", "title", "description"]

    WRITE_ACTIONS = frozenset({"create", "update", "partial_update", "destroy"})

    def get_permissions(self):
        if self.action in self.WRITE_ACTIONS:
            return [HasTenant(), RequirePermission("rubric.write")()]
        return super().get_permissions()

    def get_queryset(self):
        return (
            TestSuite.objects.filter(tenant=self.request.tenant)
            .select_related("assignment", "rubric")
            .prefetch_related("cases")
        )

    def perform_create(self, serializer):
        try:
            suite = serializer.save(tenant=self.request.tenant)
        except IntegrityError as exc:
            raise serializers.ValidationError(
                {"slug": "this tenant already has a test suite with that name"}
            ) from exc
        self._audit("test.suite.created", suite)

    def perform_update(self, serializer):
        self._audit("test.suite.updated", serializer.save())

    def perform_destroy(self, instance):
        self._audit("test.suite.deleted", instance)
        instance.delete()

    def _audit(self, action_name: str, suite: TestSuite) -> None:
        record_audit(
            tenant=self.request.tenant,
            action=action_name,
            actor=self.request.user,
            target=suite,
            payload={
                "slug": suite.slug,
                "cases": suite.cases.count(),
                "points": suite.total_points,
                "criterion": suite.criterion_key,
            },
        )

    @action(detail=True, methods=["get"])
    def plan(self, request, pk=None):
        from gradellm.testing.runner import _wrap

        suite = self.get_object()
        cases = [case for case in suite.cases.all() if case.is_active]
        return Response(
            {
                "suite": suite.slug,
                "runtime": suite.runtime,
                "setup": _wrap(suite, suite.setup_command) if suite.setup_command else "",
                "stops_on_failure": suite.stop_on_failure,
                "total_points": suite.total_points,
                "commands": [
                    {
                        "key": case.key,
                        "label": case.label,
                        "command": _wrap(suite, case.command, stdin=case.stdin),
                        "expectation": case.get_expectation_display(),
                        "expected": case.expected or str(case.expected_exit_code),
                        "timeout_s": case.effective_timeout_s,
                        "points": case.points,
                        "blocking": case.is_blocking,
                    }
                    for case in cases
                ],
                "inactive_cases": [
                    case.key for case in suite.cases.all() if not case.is_active
                ],
            }
        )


def expectation_catalogue() -> list[dict]:
    detail = {
        Expectation.EXIT_CODE: "The command exits with the code you name.",
        Expectation.STDOUT_EQUALS: "Standard output, trimmed, equals the expected text.",
        Expectation.STDOUT_CONTAINS: "Standard output contains the expected text.",
        Expectation.STDOUT_MATCHES: "Standard output matches the expected pattern.",
        Expectation.STDERR_CONTAINS: "Standard error contains the expected text.",
        Expectation.JSON_EQUALS: "Standard output parses as JSON and equals the expected JSON.",
        Expectation.FILE_EXISTS: "The named path exists once the command has run.",
    }
    return [
        {
            "name": value,
            "label": label,
            "detail": detail[value],
            "needs_expected": value != Expectation.EXIT_CODE,
        }
        for value, label in Expectation.choices
    ]


class RuntimeOptionSerializer(serializers.Serializer):
    name = serializers.CharField()
    label = serializers.CharField()


class ExpectationOptionSerializer(RuntimeOptionSerializer):
    detail = serializers.CharField()
    needs_expected = serializers.BooleanField()


class SuiteLimitsSerializer(serializers.Serializer):
    suite_timeout_s = serializers.IntegerField()
    case_timeout_s = serializers.IntegerField()


class SuiteCatalogueSerializer(serializers.Serializer):
    expectations = ExpectationOptionSerializer(many=True)
    runtimes = RuntimeOptionSerializer(many=True)
    limits = SuiteLimitsSerializer()


class TestCatalogueView(APIView):
    __test__ = False

    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(responses=SuiteCatalogueSerializer)
    def get(self, request):
        return Response(
            {
                "expectations": expectation_catalogue(),
                "runtimes": [
                    {"name": value, "label": label} for value, label in Runtime.choices
                ],
                "limits": {
                    "suite_timeout_s": MAX_SUITE_TIMEOUT_S,
                    "case_timeout_s": MAX_CASE_TIMEOUT_S,
                },
            }
        )


__all__ = [
    "TestCatalogueView",
    "TestSuiteSerializer",
    "TestSuiteViewSet",
    "expectation_catalogue",
]
