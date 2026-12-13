from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework import serializers as drf
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.params import object_body
from gradellm.api.permissions import HasTenant
from gradellm.notifications import events, serializers, services
from gradellm.notifications.models import Notification

TRUTHY = frozenset({"1", "true", "yes", "on"})


class NotificationListView(generics.ListAPIView):
    queryset = Notification.objects.none()
    permission_classes = [HasTenant]
    serializer_class = serializers.NotificationSerializer

    def get_queryset(self):
        queryset = (
            Notification.objects.filter(tenant=self.request.tenant)
            .visible_to(self.request.user)
            .select_related("target_type")
        )

        if str(self.request.query_params.get("unread", "")).lower() in TRUTHY:
            queryset = queryset.unread()

        event_type = self.request.query_params.get("event_type")
        if event_type:
            queryset = queryset.filter(event_type=event_type)

        return queryset


class SummaryView(APIView):
    permission_classes = [HasTenant]

    @extend_schema(responses=serializers.NotificationSummarySerializer)
    def get(self, request):
        summary = services.unread_summary(request.tenant, request.user)
        return Response(serializers.NotificationSummarySerializer(summary).data)


class MarkReadView(APIView):
    permission_classes = [HasTenant]

    @extend_schema(request=None, responses=serializers.NotificationSerializer)
    def post(self, request, notification_id):
        notification = services.mark_read(request.tenant, request.user, notification_id)
        if notification is None:
            raise NotFound("notification not found")
        return Response(serializers.NotificationSerializer(notification).data)


class NotificationsMarkedReadSerializer(drf.Serializer):
    marked_read = drf.IntegerField(min_value=0)


class MarkAllReadView(APIView):
    permission_classes = [HasTenant]

    @extend_schema(request=None, responses=NotificationsMarkedReadSerializer)
    def post(self, request):
        marked = services.mark_all_read(request.tenant, request.user)
        return Response({"marked_read": marked})


class NotificationEventSerializer(drf.Serializer):
    event_type = drf.CharField()
    severity = drf.CharField()
    description = drf.CharField()
    default_in_app = drf.BooleanField()
    default_push = drf.BooleanField()


class NotificationPreferencesSerializer(drf.Serializer):
    preferences = serializers.NotificationPreferenceSerializer(many=True)
    events = NotificationEventSerializer(many=True, read_only=True)


class PreferencesView(APIView):
    permission_classes = [HasTenant]

    @extend_schema(responses=NotificationPreferencesSerializer)
    def get(self, request):
        return Response(
            {
                "preferences": services.preferences_for(request.tenant, request.user),
                "events": events.describe(),
            }
        )

    @extend_schema(
        request=NotificationPreferencesSerializer, responses=NotificationPreferencesSerializer
    )
    def put(self, request):
        if getattr(request.user, "pk", None) is None:
            raise ValidationError(
                {"detail": "preferences belong to a user; a service account has none"}
            )

        entries = object_body(request).get("preferences", object_body(request))
        if not isinstance(entries, list):
            raise ValidationError({"preferences": "expected a list of preference objects"})

        serializer = serializers.NotificationPreferenceSerializer(data=entries, many=True)
        serializer.is_valid(raise_exception=True)

        resolved = services.set_preferences(
            request.tenant, request.user, serializer.validated_data
        )
        return Response(
            {"preferences": resolved, "events": events.describe()}, status=status.HTTP_200_OK
        )


__all__ = [
    "MarkAllReadView",
    "MarkReadView",
    "NotificationListView",
    "PreferencesView",
    "SummaryView",
]
