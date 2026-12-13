from __future__ import annotations

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from gradellm import gateway
from gradellm.api.permissions import HasTenant, RequirePermission


class GatewayDeploymentHealthSerializer(serializers.Serializer):
    group = serializers.CharField(allow_blank=True)
    deployment = serializers.CharField()
    provider = serializers.CharField()
    model = serializers.CharField()
    strategy = serializers.CharField()
    credential_env = serializers.CharField(allow_blank=True)
    credential_present = serializers.BooleanField()
    healthy = serializers.BooleanField()
    in_cooldown = serializers.BooleanField()
    cooldown_remaining_s = serializers.FloatField()
    quarantined = serializers.BooleanField()
    quarantine_reason = serializers.CharField(allow_blank=True)
    success_rate = serializers.FloatField(allow_null=True)
    p95_latency_s = serializers.FloatField(allow_null=True)
    samples = serializers.IntegerField()
    last_error = inline_serializer(
        name="GatewayLastError",
        fields={
            "class": serializers.CharField(),
            "message": serializers.CharField(allow_blank=True),
            "at": serializers.DateTimeField(),
        },
        allow_null=True,
    )
    weight = serializers.FloatField()
    rpm = serializers.IntegerField(allow_null=True)
    tpm = serializers.IntegerField(allow_null=True)
    context_window = serializers.IntegerField()
    configuration_error = serializers.CharField(allow_blank=True)


class GatewayAliasSerializer(serializers.Serializer):
    alias = serializers.CharField()
    points_at = serializers.CharField()
    model = serializers.CharField(allow_blank=True)
    error = serializers.CharField(allow_blank=True)


class GatewayHealthSerializer(serializers.Serializer):
    generated_at = serializers.DateTimeField()
    deployments = GatewayDeploymentHealthSerializer(many=True)
    aliases = GatewayAliasSerializer(many=True)


class GatewayHealthView(APIView):
    permission_classes = [HasTenant, RequirePermission("analytics.read")]

    @extend_schema(responses=GatewayHealthSerializer)
    def get(self, request):
        return Response(gateway.health(tenant=request.tenant))
