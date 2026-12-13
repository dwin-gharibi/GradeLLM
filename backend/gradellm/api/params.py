from __future__ import annotations

import uuid
from collections.abc import Mapping

from rest_framework.exceptions import ValidationError


def bounded_int(
    raw, *, default: int, maximum: int, minimum: int = 1, name: str = "limit"
) -> int:
    if raw in (None, ""):
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: f"expected a whole number, got {raw!r}"}) from None
    return max(minimum, min(value, maximum))


def uuid_param(raw, *, name: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except (AttributeError, TypeError, ValueError):
        raise ValidationError({name: f"expected a UUID, got {raw!r}"}) from None


def object_body(request) -> Mapping:
    data = request.data
    if isinstance(data, Mapping):
        return data
    raise ValidationError({"detail": f"expected a JSON object, got {type(data).__name__}"})


__all__ = ["bounded_int", "object_body", "uuid_param"]
