from __future__ import annotations

import codecs
import re
from contextlib import closing

from botocore.exceptions import BotoCoreError, ClientError
from django.core.files.storage import default_storage
from django.db.models.functions import Substr
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, UnsupportedMediaType
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from storages.backends.s3 import S3Storage
from storages.utils import safe_join

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.submissions.models import Asset
from gradellm.submissions.source_access import (
    SOURCE_PERMISSIONS,
    anonymous_grading,
    contains_controls,
    credential_path,
    supports_text_preview,
)
from gradellm.submissions.storage import storage_key_for

PREVIEW_BYTES = 64 * 1024
_UNSUPPORTED = "Only UTF-8 text files can be previewed."


class AssetTextPreviewSerializer(serializers.Serializer):
    text = serializers.CharField(read_only=True, allow_blank=True, trim_whitespace=False)
    truncated = serializers.BooleanField(read_only=True)


def _prefix(asset, tenant, filename):
    if not asset.storage_key:
        inline = (
            Asset.objects.filter(pk=asset.pk, tenant=tenant, submission_id=asset.submission_id)
            .values_list(Substr("text_content", 1, PREVIEW_BYTES + 1), flat=True)
            .first()
        )
        if not inline:
            raise NotFound("File unavailable.")
        return inline.encode("utf-8")

    if (
        not re.fullmatch(r"[a-f0-9]{64}", asset.content_hash)
        or filename in {"", ".", ".."}
        or "\\" in filename
        or asset.storage_key
        != storage_key_for(asset.content_hash, tenant_slug=tenant.slug, filename=filename)
    ):
        raise NotFound("File unavailable.")
    try:
        if isinstance(default_storage, S3Storage):
            response = default_storage.connection.meta.client.get_object(
                Bucket=default_storage.bucket_name,
                Key=safe_join(default_storage.location, asset.storage_key),
                Range=f"bytes=0-{PREVIEW_BYTES}",
            )
            with closing(response["Body"]) as source:
                return source.read(PREVIEW_BYTES + 1)
        with default_storage.open(asset.storage_key, "rb") as source:
            return source.read(PREVIEW_BYTES + 1)
    except (BotoCoreError, ClientError, OSError):
        raise NotFound("File unavailable.") from None


@method_decorator(never_cache, name="dispatch")
class AssetPreviewView(APIView):
    permission_classes = (
        HasTenant,
        *(RequirePermission(permission) for permission in SOURCE_PERMISSIONS),
    )
    renderer_classes = (JSONRenderer,)

    @extend_schema(responses=AssetTextPreviewSerializer)
    def get(self, request, submission_id, asset_id):
        asset = (
            Asset.objects.filter(
                tenant=request.tenant,
                submission__tenant=request.tenant,
                submission__assignment__tenant=request.tenant,
                submission_id=submission_id,
                pk=asset_id,
            )
            .select_related("submission__assignment")
            .only(
                "path",
                "kind",
                "mime_type",
                "content_hash",
                "storage_key",
                "submission__assignment__id",
                "submission__assignment__tenant_id",
            )
            .first()
        )
        if asset is None:
            raise NotFound("File unavailable.")

        if anonymous_grading(request.tenant, asset.submission.assignment):
            raise PermissionDenied("File preview is unavailable for anonymous grading.")

        if credential_path(asset.path):
            raise PermissionDenied("This file may contain credentials and cannot be previewed.")
        if not supports_text_preview(asset):
            raise UnsupportedMediaType(asset.mime_type, detail=_UNSUPPORTED)

        data = _prefix(asset, request.tenant, asset.path.rsplit("/", 1)[-1])
        truncated = len(data) > PREVIEW_BYTES
        try:
            text = codecs.getincrementaldecoder("utf-8")().decode(
                data[:PREVIEW_BYTES], final=not truncated
            )
        except UnicodeDecodeError as exc:
            raise UnsupportedMediaType(asset.mime_type, detail=_UNSUPPORTED) from exc
        if contains_controls(text):
            raise UnsupportedMediaType(asset.mime_type, detail=_UNSUPPORTED)
        return Response(
            {"text": text, "truncated": truncated},
            headers={"X-Content-Type-Options": "nosniff"},
        )
