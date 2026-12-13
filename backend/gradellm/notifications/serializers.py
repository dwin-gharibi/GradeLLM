from __future__ import annotations

from rest_framework import serializers

from gradellm.notifications import events
from gradellm.notifications.models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    target = serializers.SerializerMethodField()
    is_read = serializers.BooleanField(read_only=True)

    class Meta:
        model = Notification
        fields = (
            "id",
            "event_type",
            "severity",
            "title",
            "body",
            "target",
            "payload",
            "count",
            "created_at",
            "last_occurred_at",
            "read_at",
            "is_read",
        )
        read_only_fields = fields

    def get_target(self, notification: Notification) -> dict:
        return {
            "type": notification.target_type.model if notification.target_type_id else "",
            "id": notification.target_id,
            "path": notification.target_path,
        }


class NotificationSummarySerializer(serializers.Serializer):
    unread = serializers.IntegerField()
    by_severity = serializers.DictField(child=serializers.IntegerField())
    highest_severity = serializers.CharField(allow_null=True)
    latest_at = serializers.DateTimeField(allow_null=True)


class NotificationPreferenceSerializer(serializers.Serializer):
    event_type = serializers.CharField()
    severity = serializers.CharField(read_only=True)
    description = serializers.CharField(read_only=True)
    in_app = serializers.BooleanField()
    push = serializers.BooleanField()
    is_default = serializers.BooleanField(read_only=True)

    def validate_event_type(self, value: str) -> str:
        if value not in events.CATALOGUE:
            raise serializers.ValidationError(
                f"unknown event type: {value}. Known types: {', '.join(events.EVENT_TYPES)}"
            )
        return value


__all__ = [
    "NotificationPreferenceSerializer",
    "NotificationSerializer",
    "NotificationSummarySerializer",
]
