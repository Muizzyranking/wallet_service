import logging
from collections.abc import Callable
from functools import wraps
from typing import Any, Literal

from django.core.cache import cache
from django.http import HttpRequest

from apps.core.exceptions import RateLimited

logger = logging.getLogger(__name__)

RateLimitSubject = Literal["ip", "user"]


def get_client_ip(request: HttpRequest) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _rate_limit_subject(request: HttpRequest, per: RateLimitSubject) -> str:
    if per == "user":
        user = getattr(request, "auth", None)
        if user is not None:
            return f"user:{getattr(user, 'pk', user)}"
    return f"ip:{get_client_ip(request)}"


def enforce_rate_limit(
    request: HttpRequest,
    scope: str,
    *,
    limit: int,
    window_seconds: int,
    identifier: str | None = None,
) -> None:
    """Simple fixed-window rate limiter backed by the configured cache."""

    if limit <= 0:
        return

    subject = identifier or get_client_ip(request)
    key = f"ratelimit:{scope}:{subject}"
    try:
        added = cache.add(key, 1, timeout=window_seconds)
        count = 1 if added else cache.incr(key)
    except Exception:
        # A cache outage must not take down authentication.
        logger.exception("Rate limiter cache failure for scope=%s", scope)
        return

    if count > limit:
        raise RateLimited(retry_after=window_seconds)


def rate_limit(
    *,
    scope: str,
    limit: int,
    window_seconds: int,
    per: RateLimitSubject = "user",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Rate-limit an API operation.

    For ``per="user"``, the authenticated user is used when available; public
    operations fall back to the client IP address.
    """

    def decorator(view: Callable[..., Any]) -> Callable[..., Any]:
        def check(request: HttpRequest) -> None:
            enforce_rate_limit(
                request,
                scope,
                limit=limit,
                window_seconds=window_seconds,
                identifier=_rate_limit_subject(request, per),
            )

        @wraps(view)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            check(request)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator
