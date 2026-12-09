from typing import Any

from ninja import Schema


class ErrorDetail(Schema):
    """A single field or domain error."""

    field: str | None = None
    message: str
    code: str | None = None


class PaginationMeta(Schema):
    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool
    has_previous: bool


class ApiResponse[T](Schema):
    """
    Standard envelope for every API response.

    ``message`` is the only always-present field. ``data`` carries the
    endpoint payload, ``meta`` carries pagination or other context, and
    ``errors`` carries structured validation/domain errors.
    """

    message: str = "Request processed successfully"
    data: T | None = None
    meta: dict[str, Any] | None = None
    errors: list[ErrorDetail] | None = None


class PaginatedData[T](Schema):
    items: list[T]


def api_response(
    data: Any = None,
    message: str = "Request processed successfully",
    meta: dict[str, Any] | None = None,
    errors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a response dict without requiring a typed schema."""

    return {
        "message": message,
        "data": data,
        "meta": meta,
        "errors": errors,
    }
