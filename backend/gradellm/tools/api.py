from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm.api.permissions import HasTenant, RequirePermission
from gradellm.graders.extensions import enabled, manifest
from gradellm.tools.base import tool_registry


class ToolManifestSerializer(serializers.Serializer):
    name = serializers.CharField()
    title = serializers.CharField()
    summary = serializers.CharField()
    risk = serializers.CharField()
    requires_sandbox = serializers.BooleanField()
    scope = serializers.CharField()
    parameters = serializers.DictField()
    granted_by = serializers.ListField(child=serializers.CharField())


class ToolCatalogueSerializer(serializers.Serializer):
    tools = ToolManifestSerializer(many=True)


class ToolCatalogueView(APIView):
    permission_classes = [HasTenant, RequirePermission("rubric.read")]

    @extend_schema(responses=ToolCatalogueSerializer)
    def get(self, request):
        specs = sorted(tool_registry.all(), key=lambda spec: (spec.risk, spec.name))
        specs.extend(manifest(ext) for ext in enabled(request.tenant))
        return Response({"tools": [spec.as_dict() for spec in specs]})


__all__ = ["ToolCatalogueView"]
