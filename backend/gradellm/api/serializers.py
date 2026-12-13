from __future__ import annotations

import math

from django.db import transaction
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers
from yaml import YAMLError

from gradellm.configuration.policy import learner_citations
from gradellm.evaluation.models import EvaluationRun, EvaluationStep
from gradellm.evidence.models import Evidence
from gradellm.feedback.models import FeedbackItem, FeedbackReport
from gradellm.rubrics.models import Check, Criterion, Rubric
from gradellm.rules.models import RuleSet
from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride
from gradellm.submissions.models import Asset, Assignment, Learner, Submission


@extend_schema_serializer(
    description="Limit writable relationship choices to the workspace serving this request.",
)
class TenantRelationsSerializer(serializers.ModelSerializer):
    tenant_relations: tuple[str, ...] = ()

    def get_fields(self):
        fields = super().get_fields()
        tenant = self.context.get("tenant") or getattr(
            self.context.get("request"), "tenant", None
        )
        for name in self.tenant_relations:
            field = getattr(fields[name], "child_relation", fields[name])
            field.queryset = field.queryset.filter(tenant=tenant)
        return fields


class CheckSerializer(serializers.ModelSerializer):
    class Meta:
        model = Check
        fields = (
            "id",
            "key",
            "check_type",
            "title",
            "config",
            "weight",
            "penalty",
            "bonus",
            "is_blocking",
            "order",
        )


class CriterionSerializer(serializers.ModelSerializer):
    checks = CheckSerializer(many=True, required=False)

    class Meta:
        model = Criterion
        fields = (
            "id",
            "key",
            "title",
            "description",
            "weight",
            "order",
            "applies_to_kinds",
            "modality_weights",
            "judge_prompt",
            "score_anchors",
            "is_critical",
            "is_optional",
            "checks",
        )


class RubricSettingsSerializer(serializers.ModelSerializer):
    criteria = CriterionSerializer(many=True, required=False)

    def _criterion_snapshot(self, rows):
        saved = (
            CriterionSerializer(self.instance.criteria.all(), many=True).data
            if self.instance is not None
            else []
        )
        previous = {row["key"]: row for row in saved}
        snapshot = []
        for index, row in enumerate(saved if rows is None else rows):
            prior = previous.get(row.get("key"), {})
            criterion = {"weight": 10.0, **prior, **row, "order": row.get("order", index)}
            criterion.pop("id", None)
            old_checks = {item["key"]: item for item in prior.get("checks", [])}
            checks = []
            for position, item in enumerate(criterion.get("checks", [])):
                check = {**old_checks.get(item.get("key"), {}), **item}
                check.pop("id", None)
                check["order"] = item.get("order", position)
                checks.append(check)
            snapshot.append({**criterion, "checks": checks})
        return snapshot

    def validate_grade_bands(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("Supply a list of grades and minimum scores.")
        previous = 2
        for band in value:
            if (
                not isinstance(band, list)
                or len(band) != 2
                or not isinstance(band[0], str)
                or not band[0].strip()
                or type(band[1]) not in (float, int)
                or not 0 <= band[1] <= 1
                or band[1] >= previous
            ):
                raise serializers.ValidationError(
                    "Use a grade label and a minimum from 0 to 1, highest first."
                )
            previous = band[1]
        return value

    def validate(self, attrs):
        from gradellm.configuration.authoring import validate_document

        for field in (
            "pass_threshold",
            "review_confidence_threshold",
            "review_disagreement_threshold",
        ):
            if field in attrs and not 0 <= attrs[field] <= 1:
                raise serializers.ValidationError({field: "Use a fraction from 0 to 1."})
        total = attrs.get("total_points", getattr(self.instance, "total_points", 100))
        if not math.isfinite(total) or total <= 0:
            raise serializers.ValidationError({"total_points": "Enter a positive total."})
        if "criteria" not in attrs and (self.instance is None or "total_points" not in attrs):
            return attrs

        snapshot = self._criterion_snapshot(attrs.get("criteria"))
        if "criteria" in attrs:
            attrs["criteria"] = snapshot
        criteria = []
        for criterion in snapshot:
            checks = []
            for check in criterion.get("checks", []):
                item = dict(check)
                item["type"] = item.pop("check_type", None)
                item.pop("order", None)
                checks.append(item)
            criteria.append({**criterion, "checks": checks})
        document = {
            "slug": attrs.get("slug", getattr(self.instance, "slug", "")),
            "title": attrs.get("title", getattr(self.instance, "title", "")),
            "total_points": total,
            "criteria": criteria,
        }
        try:
            validation = validate_document(document, tenant=self.context["tenant"])
        except (TypeError, ValueError, AttributeError, YAMLError) as exc:
            raise serializers.ValidationError({"criteria": "Invalid check settings."}) from exc
        if not validation.valid:
            raise serializers.ValidationError(
                {"criteria": [str(error) for error in validation.errors]}
            )
        return attrs


class RubricVersionOverridesSerializer(RubricSettingsSerializer):
    class Meta:
        model = Rubric
        fields = (
            "title",
            "description",
            "total_points",
            "pass_threshold",
            "judge_mode",
            "voting_strategy",
            "review_confidence_threshold",
            "review_disagreement_threshold",
            "grade_bands",
            "criteria",
        )
        extra_kwargs = {name: {"required": False} for name in fields}


class RubricSerializer(RubricSettingsSerializer):
    has_runs = serializers.BooleanField(read_only=True, default=False)
    has_rubric_tests = serializers.BooleanField(read_only=True, default=False)
    total_weight = serializers.SerializerMethodField()

    class Meta:
        model = Rubric
        fields = (
            "id",
            "slug",
            "version",
            "title",
            "description",
            "total_points",
            "pass_threshold",
            "judge_mode",
            "voting_strategy",
            "review_confidence_threshold",
            "review_disagreement_threshold",
            "grade_bands",
            "fingerprint",
            "is_locked",
            "has_runs",
            "has_rubric_tests",
            "is_pipeline",
            "is_default",
            "criteria",
            "total_weight",
            "created_at",
        )
        read_only_fields = ("fingerprint", "version", "created_at")

    def validate_slug(self, value):
        if Rubric.objects.filter(
            tenant=self.context.get("tenant"), slug=value, metadata__has_key="grading_stages"
        ).exists():
            raise serializers.ValidationError("This slug belongs to a grading pipeline.")
        if (
            self.instance is None
            and Rubric.objects.filter(tenant=self.context["tenant"], slug=value).exists()
        ):
            raise serializers.ValidationError("A rubric already uses this slug.")
        return value

    def get_total_weight(self, obj: Rubric) -> float:
        return round(sum(c.weight for c in obj.criteria.all()), 2)

    @transaction.atomic
    def create(self, validated_data: dict) -> Rubric:
        criteria_data = validated_data.pop("criteria", [])
        validated_data["tenant"] = self.context["tenant"]
        rubric = Rubric.objects.create(**validated_data)
        rubric.replace_criteria(criteria_data)
        rubric.refresh_fingerprint()
        return rubric

    @transaction.atomic
    def update(self, instance, validated_data):
        criteria = validated_data.pop("criteria", None)
        rubric = super().update(instance, validated_data)
        if criteria is not None:
            rubric.replace_criteria(criteria)
        rubric.refresh_fingerprint()
        return rubric


class RuleSetSerializer(serializers.ModelSerializer):
    rule_count = serializers.SerializerMethodField()

    class Meta:
        model = RuleSet
        fields = (
            "id",
            "slug",
            "version",
            "title",
            "description",
            "source",
            "applies_to_kinds",
            "is_active",
            "rule_count",
            "created_at",
        )
        read_only_fields = ("compiled", "created_at")

    def get_rule_count(self, obj: RuleSet) -> int:
        return len(obj.compiled or [])

    def validate_source(self, value: str) -> str:
        from gradellm.core.exceptions import RuleError
        from gradellm.rules.engine import load_rules

        try:
            load_rules(value)
        except (RuleError, YAMLError, ValueError, TypeError, AttributeError) as exc:
            raise serializers.ValidationError(str(exc)) from exc
        return value


class AssetSerializer(serializers.ModelSerializer):
    class Meta:
        model = Asset
        fields = (
            "id",
            "path",
            "kind",
            "mime_type",
            "language",
            "size_bytes",
            "content_hash",
            "detected",
            "metadata",
        )
        read_only_fields = fields


class LearnerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Learner
        fields = ("id", "display_name", "email", "external_ids", "metadata")


class AssignmentSerializer(TenantRelationsSerializer):
    tenant_relations = ("default_rubric",)

    class Meta:
        model = Assignment
        fields = (
            "id",
            "slug",
            "title",
            "description",
            "instructions",
            "default_rubric",
            "due_at",
            "late_penalty_per_day",
            "metadata",
        )

    def validate_default_rubric(self, rubric):
        tenant = self.context.get("tenant")
        if rubric is not None and tenant is not None and rubric.tenant_id != tenant.id:
            raise serializers.ValidationError("rubric does not belong to this tenant")
        return rubric


class SubmissionSerializer(TenantRelationsSerializer):
    tenant_relations = ("assignment",)

    assets = AssetSerializer(many=True, read_only=True)
    learner = LearnerSerializer(read_only=True)
    asset_count = serializers.IntegerField(source="assets.count", read_only=True)
    is_late = serializers.BooleanField(read_only=True)
    latest_status = serializers.CharField(read_only=True)

    class Meta:
        model = Submission
        fields = (
            "id",
            "assignment",
            "learner",
            "source",
            "external_ref",
            "submitted_at",
            "attempt",
            "metadata",
            "assets",
            "asset_count",
            "is_late",
            "latest_status",
            "created_at",
        )
        read_only_fields = ("created_at",)


class SubmissionCreateSerializer(serializers.Serializer):
    grading_request_id = serializers.UUIDField(required=False)
    assignment = serializers.SlugRelatedField(
        slug_field="slug", queryset=Assignment.objects.none()
    )
    learner_name = serializers.CharField(required=False, allow_blank=True)
    learner_email = serializers.EmailField(required=False, allow_blank=True)
    external_learner_id = serializers.CharField(required=False, allow_blank=True)
    source = serializers.CharField(required=False, default="upload")
    external_ref = serializers.CharField(required=False, allow_blank=True)
    files = serializers.ListField(child=serializers.DictField(), required=False)
    metadata = serializers.DictField(required=False, default=dict)
    auto_evaluate = serializers.BooleanField(required=False, default=True)
    rubric_slug = serializers.CharField(required=False, allow_blank=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        tenant = self.context.get("tenant")
        if tenant is not None:
            self.fields["assignment"].queryset = Assignment.objects.filter(tenant=tenant)


class EvidenceSerializer(serializers.ModelSerializer):
    asset_path = serializers.CharField(source="asset.path", read_only=True, default=None)
    criterion_key = serializers.CharField(source="criterion.key", read_only=True, default=None)

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        if instance.hidden_test:
            representation["summary"] = instance.display_summary
            representation["value"] = {
                **{
                    k: v
                    for k, v in (instance.value or {}).items()
                    if k not in {"stdout", "stderr"}
                },
                "hidden": True,
            }
        for name, value in instance.reported_usage.items():
            representation[name] = self.fields[name].to_representation(value)
        return representation

    class Meta:
        model = Evidence
        fields = (
            "id",
            "kind",
            "modality",
            "severity",
            "key",
            "summary",
            "value",
            "normalized_value",
            "confidence",
            "weight",
            "producer",
            "producer_version",
            "judge",
            "locator",
            "artifacts",
            "asset_path",
            "criterion_key",
            "duration_ms",
            "cost_usd",
            "tokens_used",
            "cache_hit",
            "created_at",
        )
        read_only_fields = fields


class EvaluationStepSerializer(serializers.ModelSerializer):
    class Meta:
        model = EvaluationStep
        fields = (
            "id",
            "worker",
            "worker_version",
            "label",
            "status",
            "cache_hit",
            "attempts",
            "duration_ms",
            "cost_usd",
            "tokens_used",
            "error",
            "output",
            "started_at",
            "finished_at",
        )
        read_only_fields = fields


class CriterionScoreSerializer(serializers.ModelSerializer):
    criterion_key = serializers.CharField(source="criterion.key", read_only=True)
    criterion_title = serializers.CharField(source="criterion.title", read_only=True)

    class Meta:
        model = CriterionScore
        fields = (
            "criterion_key",
            "criterion_title",
            "ratio",
            "points",
            "max_points",
            "confidence",
            "interval",
            "disagreement",
            "penalty_applied",
            "bonus_applied",
            "breakdown",
            "evidence_ids",
            "needs_review",
            "review_reason",
        )
        read_only_fields = fields


class GradeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Grade
        fields = (
            "total_points",
            "max_points",
            "percentage",
            "letter",
            "passed",
            "confidence",
            "interval_low",
            "interval_high",
            "needs_human_review",
            "review_reasons",
            "adjustments",
            "released_at",
        )
        read_only_fields = fields


def learner_adjustments(adjustments):
    return [
        {
            "type": "human_override",
            "criterion": item.get("criterion"),
            "from": item.get("from"),
            "to": item.get("to"),
            "reason": "Updated after review",
        }
        if (item.get("type") or item.get("kind")) == "human_override"
        else item
        for item in adjustments or []
    ]


def learner_feedback_items(items, config):
    return [
        {**item, "citations": learner_citations(item["citations"], config)}
        if isinstance(item, dict) and item.get("citations")
        else item
        for item in items
    ]


class LearnerGradeSerializer(GradeSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["review_reasons"] = []
        data["adjustments"] = learner_adjustments(data["adjustments"])
        return data


class RunLabelSerializer(serializers.ModelSerializer):
    learner_name = serializers.CharField(read_only=True, allow_null=True)
    assignment_title = serializers.CharField(read_only=True, allow_null=True)


class EvaluationRunSerializer(RunLabelSerializer):
    is_pipeline = serializers.BooleanField(source="rubric.is_pipeline", read_only=True)
    grade = GradeSerializer(read_only=True, allow_null=True)
    criterion_scores = CriterionScoreSerializer(many=True, read_only=True)
    progress = serializers.SerializerMethodField()
    duration_ms = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = EvaluationRun
        fields = (
            "id",
            "submission",
            "rubric",
            "is_pipeline",
            "learner_name",
            "assignment_title",
            "status",
            "awaiting_dispatch",
            "options",
            "manifest",
            "started_at",
            "finished_at",
            "duration_ms",
            "total_cost_usd",
            "total_tokens",
            "error",
            "grade",
            "criterion_scores",
            "progress",
            "created_at",
        )
        read_only_fields = fields

    def get_progress(self, obj: EvaluationRun) -> dict:
        return obj.progress()


class EvaluationRunListSerializer(RunLabelSerializer):
    grade = GradeSerializer(read_only=True, allow_null=True)
    progress = serializers.SerializerMethodField()
    duration_ms = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = EvaluationRun
        fields = (
            "id",
            "submission",
            "rubric",
            "learner_name",
            "assignment_title",
            "status",
            "awaiting_dispatch",
            "started_at",
            "finished_at",
            "duration_ms",
            "total_cost_usd",
            "total_tokens",
            "grade",
            "progress",
            "created_at",
        )
        read_only_fields = fields

    def get_progress(self, obj: EvaluationRun) -> dict:
        return obj.progress()


class LearnerRunSerializer(EvaluationRunListSerializer):
    grade = LearnerGradeSerializer(read_only=True, allow_null=True)


class GradingSuiteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    slug = serializers.SlugField()
    title = serializers.CharField()
    criterion_key = serializers.CharField(allow_blank=True)
    updated_at = serializers.DateTimeField()
    active_cases = serializers.IntegerField()
    can_score = serializers.BooleanField()


class GradingOptionsSerializer(serializers.Serializer):
    brief_revision = serializers.CharField()
    panel = serializers.ListField(child=serializers.CharField())
    max_panel_size = serializers.IntegerField()
    panel_enabled = serializers.BooleanField()
    tests_enabled = serializers.BooleanField()
    suites = GradingSuiteSerializer(many=True)


class RunCreateSerializer(serializers.Serializer):
    grading_request_id = serializers.UUIDField(required=False)
    reviewed_brief = serializers.RegexField(
        r"^[a-f0-9]{64}$",
        required=False,
        help_text="The brief_revision from grading options for the reviewed assignment and rubric.",
    )
    reviewed_attempt = serializers.IntegerField(
        min_value=1,
        required=False,
        help_text="The attempt number from the submission whose files you reviewed.",
    )
    submission = serializers.UUIDField()
    rubric = serializers.UUIDField(required=False)
    options = serializers.DictField(required=False, default=dict)


class RunAcceptedSerializer(serializers.Serializer):
    run = EvaluationRunSerializer()
    task_id = serializers.CharField(allow_blank=True)


class FeedbackItemSerializer(serializers.ModelSerializer):
    criterion_key = serializers.CharField(source="criterion.key", read_only=True, default=None)

    class Meta:
        model = FeedbackItem
        fields = (
            "id",
            "sentiment",
            "body",
            "citations",
            "importance",
            "points_impact",
            "criterion_key",
            "language",
            "is_edited",
        )


class FeedbackReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeedbackReport
        fields = ("summary", "body", "language", "is_rtl", "released_at", "created_at")
        read_only_fields = fields


class ScoreOverrideSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScoreOverride
        fields = (
            "id",
            "run",
            "criterion",
            "original_points",
            "new_points",
            "reason",
            "use_for_calibration",
            "created_at",
        )
        read_only_fields = ("original_points", "created_at")
