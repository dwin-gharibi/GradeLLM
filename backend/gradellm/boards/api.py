from __future__ import annotations

from django.db.models import F, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.decorators import action, authentication_classes, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.api.serializers import TenantRelationsSerializer
from gradellm.api.throttling import ResilientAnonRateThrottle
from gradellm.boards import services
from gradellm.boards.models import ParticipantLink, Scoreboard, Visibility
from gradellm.tenancy.services import record_audit


class ShareThrottle(ResilientAnonRateThrottle):
    scope = "share"


class ScoreboardSerializer(TenantRelationsSerializer):
    tenant_relations = ("assignments",)
    entrants = serializers.SerializerMethodField()
    share_url = serializers.SerializerMethodField()

    class Meta:
        model = Scoreboard
        fields = (
            "id",
            "slug",
            "title",
            "description",
            "assignments",
            "visibility",
            "naming",
            "ranking",
            "released_only",
            "include_held",
            "hide_flagged",
            "frozen_at",
            "opens_at",
            "closes_at",
            "limit",
            "refresh_seconds",
            "is_active",
            "share_token",
            "share_url",
            "entrants",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "share_token",
            "share_url",
            "entrants",
            "created_at",
            "updated_at",
        )

    def get_entrants(self, board: Scoreboard) -> int:
        return services.standings(board).entrants

    def get_share_url(self, board: Scoreboard) -> str:
        if board.visibility == Visibility.PRIVATE:
            return ""
        return f"/board/{board.share_token}"

    def validate_refresh_seconds(self, value: int) -> int:
        if value < 5:
            raise serializers.ValidationError(
                "Under five seconds every viewer's browser hammers the API for a "
                "table that has not changed. Five is the floor."
            )
        return value

    def validate(self, attrs: dict) -> dict:
        opens = attrs.get("opens_at", getattr(self.instance, "opens_at", None))
        closes = attrs.get("closes_at", getattr(self.instance, "closes_at", None))
        if opens and closes and closes <= opens:
            raise serializers.ValidationError(
                {"closes_at": "A board cannot close before it opens."}
            )

        slug = attrs.get("slug", getattr(self.instance, "slug", None))
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is not None:
            assignments = attrs.get("assignments")
            if assignments:
                foreign = [a for a in assignments if a.tenant_id != tenant.id]
                if foreign:
                    raise serializers.ValidationError(
                        {"assignments": "all assignments must belong to this tenant"}
                    )
        if slug and tenant is not None:
            clash = Scoreboard.objects.filter(tenant=tenant, slug=slug)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError(
                    {"slug": f"This workspace already has a board at {slug!r}."}
                )
        return attrs


class ParticipantLinkSerializer(TenantRelationsSerializer):
    tenant_relations = ("learner", "scoreboard")
    learner_name = serializers.CharField(source="learner.display_name", read_only=True)
    url = serializers.SerializerMethodField()
    is_usable = serializers.BooleanField(read_only=True)

    class Meta:
        model = ParticipantLink
        fields = (
            "id",
            "learner",
            "learner_name",
            "scoreboard",
            "handle",
            "token",
            "url",
            "expires_at",
            "revoked_at",
            "is_usable",
            "views",
            "last_seen_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "token",
            "url",
            "views",
            "last_seen_at",
            "created_at",
            "is_usable",
            "learner_name",
        )

    def get_url(self, link: ParticipantLink) -> str:
        return f"/me/{link.token}"

    def validate(self, attrs: dict) -> dict:
        request = self.context.get("request")
        tenant = getattr(request, "tenant", None)
        if tenant is not None:
            learner = attrs.get("learner", getattr(self.instance, "learner", None))
            if learner is not None and learner.tenant_id != tenant.id:
                raise serializers.ValidationError(
                    {"learner": "learner does not belong to this tenant"}
                )
            board = attrs.get("scoreboard", getattr(self.instance, "scoreboard", None))
            if board is not None and board.tenant_id != tenant.id:
                raise serializers.ValidationError(
                    {"scoreboard": "scoreboard does not belong to this tenant"}
                )
        return attrs


class StandingRowSerializer(serializers.Serializer):
    position = serializers.IntegerField()
    label = serializers.CharField()
    points = serializers.FloatField()
    max_points = serializers.FloatField()
    percentage = serializers.FloatField()
    letter = serializers.CharField()
    attempts = serializers.IntegerField()
    at = serializers.DateTimeField()
    is_you = serializers.BooleanField()


class BoardHeaderSerializer(serializers.Serializer):
    slug = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField()
    ranking = serializers.CharField()
    naming = serializers.CharField()
    refresh_seconds = serializers.IntegerField()
    is_open = serializers.BooleanField()
    opens_at = serializers.DateTimeField(allow_null=True)
    closes_at = serializers.DateTimeField(allow_null=True)
    frozen_at = serializers.DateTimeField(allow_null=True)


class StandingsSerializer(serializers.Serializer):
    board = BoardHeaderSerializer()
    entrants = serializers.IntegerField()
    generated_at = serializers.DateTimeField()
    frozen = serializers.BooleanField()
    rows = StandingRowSerializer(many=True)


class RefusalSerializer(serializers.Serializer):
    detail = serializers.CharField()
    opens_at = serializers.DateTimeField(allow_null=True, required=False)
    closes_at = serializers.DateTimeField(allow_null=True, required=False)


class RotatedTokenSerializer(serializers.Serializer):
    share_token = serializers.CharField()
    share_url = serializers.CharField()


class FeedbackLineSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    title = serializers.CharField()
    body = serializers.CharField()
    kind = serializers.CharField()


class AttemptSerializer(serializers.Serializer):
    run_id = serializers.UUIDField()
    assignment = serializers.CharField()
    at = serializers.DateTimeField()
    points = serializers.FloatField()
    max_points = serializers.FloatField()
    percentage = serializers.FloatField()
    letter = serializers.CharField()
    passed = serializers.BooleanField()
    summary = serializers.CharField()
    feedback = FeedbackLineSerializer(many=True)


class SkillSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    samples = serializers.IntegerField()
    first = serializers.FloatField()
    latest = serializers.FloatField()
    best = serializers.FloatField()
    mean = serializers.FloatField()
    trend = serializers.FloatField()


class StandingSerializer(serializers.Serializer):
    board = BoardHeaderSerializer()
    entrants = serializers.IntegerField()
    frozen = serializers.BooleanField()
    position = serializers.IntegerField(allow_null=True)
    points = serializers.FloatField(allow_null=True)
    nearby = StandingRowSerializer(many=True)


class DashboardSerializer(serializers.Serializer):
    you = serializers.DictField()
    attempts = AttemptSerializer(many=True)
    pending = serializers.IntegerField()
    skills = SkillSerializer(many=True)
    improving = serializers.ListField(child=serializers.CharField())
    weakest = serializers.ListField(child=serializers.CharField())
    standing = StandingSerializer(allow_null=True)


class ScoreboardViewSet(viewsets.ModelViewSet):
    queryset = Scoreboard.objects.none()
    serializer_class = ScoreboardSerializer
    permission_classes = [HasTenant, RequirePermission("run.read")]

    def get_queryset(self):
        return Scoreboard.objects.filter(tenant=self.request.tenant).prefetch_related(
            "assignments"
        )

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy", "rotate"):
            return [HasTenant(), RequirePermission("rubric.write")()]
        return super().get_permissions()

    def perform_create(self, serializer):
        board = serializer.save(
            tenant=self.request.tenant,
            created_by=self.request.user if self.request.user.pk else None,
        )
        record_audit(
            tenant=self.request.tenant,
            action="scoreboard.created",
            actor=self.request.user,
            target=board,
            payload={"slug": board.slug, "visibility": board.visibility},
        )

    def perform_update(self, serializer):
        board = serializer.save()
        services.invalidate(board)
        record_audit(
            tenant=self.request.tenant,
            action="scoreboard.updated",
            actor=self.request.user,
            target=board,
            payload={"slug": board.slug, "visibility": board.visibility},
        )

    @extend_schema(responses={200: StandingsSerializer})
    @action(detail=True, methods=["get"])
    def standings(self, request, pk=None):
        board = self.get_object()
        table = services.standings(board, fresh=request.query_params.get("fresh") == "1")
        return Response(table.as_dict())

    @extend_schema(request=None, responses={200: RotatedTokenSerializer})
    @action(detail=True, methods=["post"])
    def rotate(self, request, pk=None):
        board = self.get_object()
        token = board.rotate_token()
        record_audit(
            tenant=request.tenant,
            action="scoreboard.token_rotated",
            actor=request.user,
            target=board,
            payload={"slug": board.slug},
        )
        return Response({"share_token": token, "share_url": f"/board/{token}"})


class ParticipantLinkViewSet(viewsets.ModelViewSet):
    queryset = ParticipantLink.objects.none()
    serializer_class = ParticipantLinkSerializer
    permission_classes = [
        HasTenant,
        RequirePermission("submission.read"),
        RequirePermission("submission.write"),
    ]

    def get_queryset(self):
        queryset = ParticipantLink.objects.filter(tenant=self.request.tenant).select_related(
            "learner"
        )
        board = self.request.query_params.get("scoreboard")
        if board:
            queryset = queryset.filter(scoreboard_id=board)
        return queryset

    def perform_create(self, serializer):
        link = serializer.save(tenant=self.request.tenant)
        record_audit(
            tenant=self.request.tenant,
            action="participant_link.issued",
            actor=self.request.user,
            target=link.learner,
            payload={"learner": str(link.learner_id), "scoreboard": str(link.scoreboard_id)},
        )

    @extend_schema(request=None, responses={200: ParticipantLinkSerializer})
    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        link = self.get_object()
        link.revoked_at = timezone.now()
        link.save(update_fields=["revoked_at", "updated_at"])
        record_audit(
            tenant=request.tenant,
            action="participant_link.revoked",
            actor=request.user,
            target=link.learner,
            payload={"link": str(link.id)},
        )
        return Response(ParticipantLinkSerializer(link).data)


@authentication_classes([])
@permission_classes([])
class PublicScoreboardView(APIView):
    throttle_classes = [ShareThrottle]

    @extend_schema(
        responses={
            200: StandingsSerializer,
            403: RefusalSerializer,
            404: RefusalSerializer,
            409: RefusalSerializer,
        }
    )
    def get(self, request, token: str):
        board = Scoreboard.objects.filter(
            share_token=token, is_active=True, tenant__is_active=True
        ).first()
        if board is None or board.visibility == Visibility.PRIVATE:
            return Response({"detail": "That scoreboard is not shared."}, status=404)
        if not board.is_open:
            return Response(
                {
                    "detail": "That scoreboard is not open right now.",
                    "opens_at": board.opens_at.isoformat() if board.opens_at else None,
                    "closes_at": board.closes_at.isoformat() if board.closes_at else None,
                },
                status=409,
            )
        if board.visibility == Visibility.PARTICIPANTS:
            return Response(
                {"detail": "This board is only visible through an entrant's own link."},
                status=403,
            )
        return Response(
            services.standings(board, shared=True).as_dict(),
            headers={"Cache-Control": "private, no-store"},
        )


@authentication_classes([])
@permission_classes([])
class ParticipantDashboardView(APIView):
    throttle_classes = [ShareThrottle]

    @extend_schema(responses={200: DashboardSerializer, 404: RefusalSerializer})
    def get(self, request, token: str):
        link = (
            ParticipantLink.objects.select_related("learner", "scoreboard")
            .filter(
                Q(scoreboard__isnull=True) | Q(scoreboard__tenant_id=F("tenant_id")),
                token=token,
                tenant__is_active=True,
                learner__tenant_id=F("tenant_id"),
            )
            .first()
        )
        if link is None or not link.is_usable:
            return Response({"detail": "That link is no longer valid."}, status=404)
        link.record_view()
        return Response(
            services.dashboard(link), headers={"Cache-Control": "private, no-store"}
        )


@authentication_classes([])
@permission_classes([])
class ParticipantStandingsView(APIView):
    throttle_classes = [ShareThrottle]

    @extend_schema(
        responses={
            200: StandingsSerializer,
            404: RefusalSerializer,
            409: RefusalSerializer,
        }
    )
    def get(self, request, token: str):
        link = (
            ParticipantLink.objects.select_related("learner", "scoreboard")
            .filter(
                Q(scoreboard__isnull=True) | Q(scoreboard__tenant_id=F("tenant_id")),
                token=token,
                tenant__is_active=True,
                learner__tenant_id=F("tenant_id"),
            )
            .first()
        )
        if (
            link is None
            or not link.is_usable
            or link.scoreboard_id is None
            or link.scoreboard.visibility not in (Visibility.LINK, Visibility.PARTICIPANTS)
        ):
            return Response({"detail": "That link is no longer valid."}, status=404)
        board = link.scoreboard
        if not board.is_open:
            return Response({"detail": "That scoreboard is not open right now."}, status=409)
        return Response(
            services.standings(board, shared=True).as_dict(you=str(link.learner_id)),
            headers={"Cache-Control": "private, no-store"},
        )
