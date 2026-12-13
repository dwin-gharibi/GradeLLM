from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.api.throttling import ResilientScopedRateThrottle
from gradellm.core.exceptions import ConfigurationError
from gradellm.judges import inspect
from gradellm.media.attachments import MAX_MEDIA_BYTES
from gradellm.media.providers.ocr import LOCAL_OCR_LANGUAGES

MAX_FILES = 8


class InspectFileSerializer(serializers.Serializer):
    path = serializers.CharField(max_length=512)
    content_base64 = serializers.CharField()


class InspectSerializer(serializers.Serializer):
    files = InspectFileSerializer(
        many=True, help_text="Supply one to eight files. For OCR the combined limit is 8 MiB."
    )
    image_mode = serializers.ChoiceField(choices=["native", "ocr"], default="native")
    ocr_language = serializers.ChoiceField(choices=LOCAL_OCR_LANGUAGES, default="eng")

    def validate_files(self, value):
        if not value:
            raise serializers.ValidationError("pass at least one file")
        if len(value) > MAX_FILES:
            raise serializers.ValidationError(f"at most {MAX_FILES} files in one call")
        return value


class FileReadingSerializer(serializers.Serializer):
    path = serializers.CharField()
    kind = serializers.CharField()
    language = serializers.CharField()
    mime_type = serializers.CharField()
    size_bytes = serializers.IntegerField()
    media_mode = serializers.CharField()
    ocr_language = serializers.CharField(required=False)
    workers = serializers.ListField(child=serializers.CharField())
    facts = serializers.IntegerField()
    included_facts = serializers.IntegerField(
        allow_null=True, help_text="Null for inspections that have not been sent for grading."
    )
    excerpt_bytes = serializers.IntegerField()
    excerpt_truncated = serializers.BooleanField()
    unavailable = serializers.ListField(child=serializers.CharField())
    warnings = serializers.ListField(child=serializers.CharField())
    error = serializers.CharField()


class FilePreviewSerializer(FileReadingSerializer):
    findings = serializers.ListField(child=serializers.DictField())
    excerpt = serializers.CharField(max_length=4000)


class InspectionReportSerializer(serializers.Serializer):
    read = FilePreviewSerializer(many=True)


class InspectView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]
    throttle_classes = [ResilientScopedRateThrottle]
    throttle_scope = "inspect"

    @extend_schema(
        request=InspectSerializer, responses={200: InspectionReportSerializer, 400: dict}
    )
    def post(self, request):
        payload = InspectSerializer(data=request.data)
        payload.is_valid(raise_exception=True)

        readings = []
        ocr_images = []
        ocr = payload.validated_data["image_mode"] == "ocr"
        total_bytes = 0
        try:
            for upload in payload.validated_data["files"]:
                data = inspect.decode_upload(upload["content_base64"], path=upload["path"])
                total_bytes += len(data)
                if ocr and total_bytes > MAX_MEDIA_BYTES:
                    raise ConfigurationError("Uploads together exceed the 8 MiB limit.")
                reading = inspect.inspect(
                    data, path=upload["path"], tenant_slug=request.tenant.slug
                )
                if ocr and not reading.error and reading.mime_type.startswith("image/"):
                    ocr_images.append((reading, data))
                readings.append(reading)
            inspect.read_image_text(ocr_images, payload.validated_data["ocr_language"])
        except ConfigurationError as exc:
            raise serializers.ValidationError({"files": str(exc)}) from exc

        return Response(
            {
                "read": [
                    {
                        **reading.as_dict(),
                        "findings": reading.facts,
                        "excerpt": reading.excerpt[:4000],
                    }
                    for reading in readings
                ]
            }
        )


__all__ = ["InspectView"]
