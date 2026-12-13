from __future__ import annotations

from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from gradellm.core.requests import client_ip
from gradellm.integrations.webhooks.framework import receive


def request_headers(request) -> dict[str, str]:
    headers = {
        key[5:].replace("_", "-"): value
        for key, value in request.META.items()
        if key.startswith("HTTP_")
    }
    for key in ("CONTENT_TYPE", "CONTENT_LENGTH"):
        if request.META.get(key):
            headers[key.replace("_", "-")] = request.META[key]
    return headers


@csrf_exempt
@extend_schema(
    description="Post the original provider payload with the configured signature headers. Retried deliveries return success without importing a second submission.",
    request={"application/json": {"type": "object", "additionalProperties": True}},
    responses={
        200: {
            "type": "object",
            "required": ["accepted", "duplicate", "ingested"],
            "properties": {
                "accepted": {"type": "boolean"},
                "duplicate": {"type": "boolean"},
                "ingested": {"type": "integer", "minimum": 0},
            },
        },
        400: OpenApiResponse(dict, description="Unrecognized event or invalid payload."),
        401: OpenApiResponse(dict, description="Missing, invalid or expired signature."),
        404: OpenApiResponse(dict, description="Unknown or inactive webhook."),
        413: OpenApiResponse(dict, description="Delivery exceeds the size limit."),
        429: OpenApiResponse(dict, description="Delivery rate exceeded."),
        500: OpenApiResponse(dict, description="Receiver configuration or ingestion failed."),
    },
)
@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
def receive_webhook(request, connection_id):
    result = receive(
        connection_id,
        headers=request_headers(request),
        body=request.body,
        remote_addr=client_ip(request),
    )
    response = Response(result.body, status=result.http_status)
    for name, value in result.headers.items():
        response[name] = value
    return response


urlpatterns = [
    path("<uuid:connection_id>/", receive_webhook, name="integration-webhook-verified"),
]


__all__ = ["receive_webhook", "request_headers", "urlpatterns"]
