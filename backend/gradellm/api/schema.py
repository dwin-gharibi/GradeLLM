from __future__ import annotations

from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema

from gradellm.api.descriptions import OPERATION_DESCRIPTIONS


class DescribedAutoSchema(AutoSchema):
    def get_description(self) -> str:
        described = OPERATION_DESCRIPTIONS.get(self.get_operation_id())
        return described if described else super().get_description()


class ApiKeyScheme(OpenApiAuthenticationExtension):
    target_class = "gradellm.api.auth.ApiKeyAuthentication"
    name = "apiKey"

    def get_security_definition(self, auto_schema) -> dict:
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "glm_...",
            "description": (
                "A tenant API key, sent as `Authorization: Bearer glm_...`. "
                "Keys belong to one tenant and carry scopes; a key without the "
                "scope an operation needs is refused rather than ignored."
            ),
        }


__all__ = ["ApiKeyScheme", "DescribedAutoSchema"]
