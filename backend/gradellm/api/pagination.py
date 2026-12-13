from __future__ import annotations

from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import CursorPagination, PageNumberPagination

from gradellm.api.params import uuid_param


class SteerablePagination(PageNumberPagination):
    page_size_query_param = "page_size"

    max_page_size = 200

    def get_page_size(self, request):
        raw = request.query_params.get(self.page_size_query_param) or request.query_params.get(
            "limit"
        )
        if raw:
            try:
                size = int(raw)
            except (TypeError, ValueError):
                return self.page_size
            if size > 0:
                return min(size, self.max_page_size)
        return self.page_size


class _DirectoryCursor(CursorPagination):
    def get_ordering(self, request, queryset, view):
        order = request.query_params.get("ordering") or "id"
        if order not in ("id", "-id"):
            raise ValidationError({"ordering": "Cursor pagination requires id or -id."})
        return (order,)

    def decode_cursor(self, request):
        cursor = super().decode_cursor(request)
        if cursor is not None:
            if cursor.offset or not cursor.position:
                raise NotFound(self.invalid_cursor_message)
            uuid_param(cursor.position, name="cursor")
        return cursor


class DirectoryPagination(SteerablePagination):
    _cursor: _DirectoryCursor | None = None

    def paginate_queryset(self, queryset, request, view=None):
        if request.query_params.get("pagination") == "cursor":
            if request.query_params.get("page"):
                raise ValidationError({"page": "Follow cursor links instead of page numbers."})
            self._cursor = _DirectoryCursor()
            self._cursor.page_size = self.get_page_size(request)
            return self._cursor.paginate_queryset(queryset, request, view=view)

        ordering = queryset.query.order_by or queryset.model._meta.ordering
        if not any(field in ("id", "-id", "pk", "-pk") for field in ordering):
            queryset = queryset.order_by(*ordering, "id")
        return super().paginate_queryset(queryset, request, view=view)

    def get_paginated_response(self, data):
        if self._cursor is not None:
            return self._cursor.get_paginated_response(data)
        return super().get_paginated_response(data)

    def get_schema_operation_parameters(self, view):
        return [
            *super().get_schema_operation_parameters(view),
            {
                "name": "pagination",
                "in": "query",
                "required": False,
                "description": (
                    "Use cursor for large exports without a total count. "
                    "Orders by id or -id. Follow next and previous links."
                ),
                "schema": {"type": "string", "enum": ["page", "cursor"]},
            },
            {
                "name": "cursor",
                "in": "query",
                "required": False,
                "description": "Opaque continuation token for pagination=cursor.",
                "schema": {"type": "string"},
            },
        ]

    def get_paginated_response_schema(self, schema):
        response = super().get_paginated_response_schema(schema)
        response["required"] = ["results"]
        response["properties"]["count"]["description"] = "Only returned for numbered pages."
        return response


class EvidenceCursorPagination(CursorPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 200
    ordering = ("-created_at", "-id")


__all__ = ["DirectoryPagination", "EvidenceCursorPagination", "SteerablePagination"]
