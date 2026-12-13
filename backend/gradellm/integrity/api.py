from __future__ import annotations

from django.db.models import Q
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.integrity.models import FlagCategory, FlagState, ReviewFlag
from gradellm.integrity.services import resolve_flag


class ReviewFlagSerializer(serializers.ModelSerializer):
    learner = serializers.SerializerMethodField()
    assignment = serializers.SerializerMethodField()
    reviewer = serializers.SerializerMethodField()

    class Meta:
        model = ReviewFlag
        fields = (
            "id",
            "run",
            "submission",
            "learner",
            "assignment",
            "category",
            "key",
            "state",
            "score",
            "severity",
            "summary",
            "signals",
            "locator",
            "blocks_release",
            "reviewer",
            "reviewed_at",
            "resolution_note",
            "created_at",
        )
        read_only_fields = fields

    def get_learner(self, flag: ReviewFlag) -> str:
        learner = flag.submission.learner
        return str(learner) if learner else "anonymous"

    def get_assignment(self, flag: ReviewFlag) -> str:
        return flag.submission.assignment.title

    def get_reviewer(self, flag: ReviewFlag) -> str:
        return str(flag.reviewer) if flag.reviewer_id else ""


class ResolveSerializer(serializers.Serializer):
    state = serializers.ChoiceField(
        choices=[FlagState.UPHELD, FlagState.CLEARED, FlagState.DISMISSED]
    )
    note = serializers.CharField(allow_blank=True, required=False, default="")

    def validate(self, attrs: dict) -> dict:
        if attrs["state"] == FlagState.UPHELD and not (attrs.get("note") or "").strip():
            raise serializers.ValidationError(
                {
                    "note": (
                        "Upholding a flag counts against a person. Say what you "
                        "looked at and what convinced you."
                    )
                }
            )
        return attrs


class ReviewFlagViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ReviewFlag.objects.none()
    serializer_class = ReviewFlagSerializer
    permission_classes = [HasTenant, RequirePermission("run.read")]

    def get_queryset(self):
        queryset = ReviewFlag.objects.filter(tenant=self.request.tenant).select_related(
            "submission__learner", "submission__assignment", "reviewer"
        )
        params = self.request.query_params
        state = params.get("state")
        if state == "open":
            queryset = queryset.filter(state=FlagState.OPEN)
        elif state in dict(FlagState.choices):
            queryset = queryset.filter(state=state)
        category = params.get("category")
        if category in dict(FlagCategory.choices):
            queryset = queryset.filter(category=category)
        run = params.get("run")
        if run:
            queryset = queryset.filter(run_id=run)
        search = (params.get("q") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(summary__icontains=search)
                | Q(submission__learner__display_name__icontains=search)
                | Q(submission__assignment__title__icontains=search)
            )
        return queryset

    def get_permissions(self):
        if self.action == "resolve":
            return [HasTenant(), RequirePermission("run.override")()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        flag = self.get_object()
        payload = ResolveSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        resolve_flag(
            flag=flag,
            state=payload.validated_data["state"],
            actor=request.user,
            note=payload.validated_data.get("note", ""),
        )
        return Response(ReviewFlagSerializer(flag).data)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        queryset = ReviewFlag.objects.filter(tenant=request.tenant)
        by_category = {
            category: queryset.filter(category=category, state=FlagState.OPEN).count()
            for category, _ in FlagCategory.choices
        }
        return Response(
            {
                "open": queryset.filter(state=FlagState.OPEN).count(),
                "blocking": queryset.filter(state=FlagState.OPEN, blocks_release=True).count(),
                "by_category": by_category,
                "categories": [
                    {"value": value, "label": label} for value, label in FlagCategory.choices
                ],
                "states": [
                    {"value": value, "label": label} for value, label in FlagState.choices
                ],
            }
        )
