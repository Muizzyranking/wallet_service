from typing import Any


class APIException(Exception):
    """
    Domain exception raised anywhere in the application.

    The global handler in ``apps.core.api`` turns this into the standard
    ``{message, data, meta, errors}`` envelope. Endpoints should not catch
    this exception.
    """

    def __init__(
        self,
        message: str = "Request failed",
        status_code: int = 400,
        *,
        errors: list[dict[str, Any]] | dict[str, Any] | None = None,
        meta: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.errors = errors
        self.meta = meta
        self.headers = headers or {}
        super().__init__(message)


class NotFound(APIException):
    def __init__(self, message: str = "Resource not found", **kwargs: Any) -> None:
        super().__init__(message, 404, **kwargs)


class Unauthorized(APIException):
    def __init__(self, message: str = "Authentication required", **kwargs: Any) -> None:
        super().__init__(message, 401, **kwargs)


class Forbidden(APIException):
    def __init__(
        self, message: str = "You do not have permission to do that", **kwargs: Any
    ) -> None:
        super().__init__(message, 403, **kwargs)


class Conflict(APIException):
    def __init__(self, message: str = "Resource conflict", **kwargs: Any) -> None:
        super().__init__(message, 409, **kwargs)


class RateLimited(APIException):
    def __init__(
        self, message: str = "Too many requests", retry_after: int = 60, **kwargs: Any
    ) -> None:
        super().__init__(
            message,
            429,
            headers={"Retry-After": str(retry_after)},
            **kwargs,
        )
