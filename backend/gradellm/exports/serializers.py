from __future__ import annotations

from rest_framework import serializers

from gradellm.exports.base import exporter_registry
from gradellm.exports.models import ExportJob


class ExportJobSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()
    duration_ms = serializers.SerializerMethodField()

    class Meta:
        model = ExportJob
        fields = (
            "id",
            "assignment",
            "run_ids",
            "formats",
            "redact",
            "status",
            "error",
            "size_bytes",
            "item_count",
            "contents",
            "created_at",
            "started_at",
            "finished_at",
            "expires_at",
            "duration_ms",
            "download_url",
        )
        read_only_fields = (
            "id",
            "status",
            "error",
            "size_bytes",
            "item_count",
            "contents",
            "created_at",
            "started_at",
            "finished_at",
            "expires_at",
        )

    def get_duration_ms(self, obj: ExportJob) -> int | None:
        return obj.duration_ms()

    def get_download_url(self, obj: ExportJob) -> str:
        if not obj.is_downloadable:
            return ""
        from django.urls import reverse

        from gradellm.exports.signing import issue_token

        path = reverse("export-download", kwargs={"token": issue_token(obj)})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path


class ExportJobCreateSerializer(serializers.Serializer):
    assignment = serializers.UUIDField(required=False, allow_null=True)
    run_ids = serializers.ListField(child=serializers.UUIDField(), required=False, default=list)
    formats = serializers.ListField(child=serializers.CharField(), required=False, default=list)
    redact = serializers.BooleanField(required=False, default=False)

    def validate_formats(self, value: list[str]) -> list[str]:
        unknown = [name for name in value if name not in exporter_registry]
        if unknown:
            raise serializers.ValidationError(
                f"unknown format(s): {', '.join(sorted(unknown))}. "
                f"Available: {', '.join(exporter_registry.names())}"
            )
        return value

    def validate(self, attrs: dict) -> dict:
        if bool(attrs.get("assignment")) == bool(attrs.get("run_ids")):
            raise serializers.ValidationError(
                "Provide either an assignment id or a non-empty run_ids list."
            )
        return attrs
