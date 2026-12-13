from __future__ import annotations

from rest_framework import serializers


class RequeueSerializer(serializers.Serializer):
    bust_cache = serializers.BooleanField(required=False, default=False)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class RejudgeSerializer(serializers.Serializer):
    judges = serializers.ListField(child=serializers.CharField(), allow_empty=False)
    criteria = serializers.ListField(
        child=serializers.CharField(), required=False, allow_null=True, default=None
    )
    stance = serializers.CharField(
        required=False, allow_null=True, allow_blank=True, default=None
    )
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField()


class OverrideSerializer(serializers.Serializer):
    criterion = serializers.CharField()
    points = serializers.FloatField()
    reason = serializers.CharField()
    use_for_calibration = serializers.BooleanField(required=False, default=True)


class EstimateSerializer(serializers.Serializer):
    action = serializers.CharField()
    judges = serializers.CharField(required=False, allow_blank=True, default="")
    criteria = serializers.CharField(required=False, allow_blank=True, default="")

    def to_internal_value(self, data: dict) -> dict:
        value = super().to_internal_value(data)
        value["judges"] = _split(value.get("judges")) or None
        value["criteria"] = _split(value.get("criteria")) or None
        return value


def _split(raw: str | None) -> list[str]:
    return [part.strip() for part in (raw or "").split(",") if part.strip()]


class BulkSerializer(serializers.Serializer):
    action = serializers.CharField()
    run_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False)
    params = serializers.DictField(required=False, default=dict)
