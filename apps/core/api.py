import json
import logging

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import Http404
from ninja import NinjaAPI
from ninja.errors import AuthenticationError, HttpError, ValidationError
from ninja_extra.exceptions import NotAuthenticated
from ninja_jwt.exceptions import InvalidToken as NinjaJwtInvalidToken

from apps.accounts.api import router as auth_router
from apps.admin_api.api import router as admin_api_router
from apps.api_keys.api import router as api_keys_router
from apps.core.exceptions import APIException
from apps.notifications.api import router as notifications_router
from apps.payments.api import router as payments_router
from apps.payouts.api import router as payouts_router
from apps.subscriptions.api import router as subscriptions_router
from apps.wallet.api import router as wallet_router

logger = logging.getLogger(__name__)

api = NinjaAPI(
    title=settings.PROJECT_NAME,
    version=settings.API_VERSION,
    description=settings.PROJECT_DESCRIPTION,
)


def _error_response(request, message: str, status_code: int, errors=None, meta=None, headers=None):
    response = api.create_response(
        request,
        {
            "message": message,
            "data": None,
            "meta": meta,
            "errors": errors,
        },
        status=status_code,
    )
    for key, value in (headers or {}).items():
        response[key] = value
    return response


@api.exception_handler(APIException)
def handle_api_exception(request, exc: APIException):
    return _error_response(
        request,
        exc.message,
        exc.status_code,
        errors=exc.errors,
        meta=exc.meta,
        headers=exc.headers,
    )


@api.exception_handler(ValidationError)
def handle_validation_exception(request, exc: ValidationError):
    errors = []
    for error in getattr(exc, "errors", []):
        loc = error.get("loc", [])
        field = ".".join(
            str(part)
            for part in loc
            if part not in {"body", "payload", "query", "path"}
        )
        errors.append(
            {
                "field": field or None,
                "message": error.get("msg", "Invalid value"),
                "code": error.get("type"),
            }
        )
    return _error_response(request, "Validation failed", 422, errors=errors)


@api.exception_handler(NinjaJwtInvalidToken)
@api.exception_handler(NotAuthenticated)
@api.exception_handler(AuthenticationError)
def handle_authentication_exception(request, exc):
    return _error_response(request, "Invalid or expired token", 401)


@api.exception_handler(PermissionDenied)
def handle_permission_exception(request, exc: PermissionDenied):
    return _error_response(request, "You do not have permission to do that", 403)


@api.exception_handler(Http404)
def handle_not_found(request, exc: Http404):
    return _error_response(request, "Resource not found", 404)


@api.exception_handler(HttpError)
def handle_http_error(request, exc: HttpError):
    message = getattr(exc, "message", None) or str(exc) or "Request failed"
    return _error_response(request, message, getattr(exc, "status_code", 400))


@api.exception_handler(json.JSONDecodeError)
def handle_json_decode_error(request, exc: json.JSONDecodeError):
    return _error_response(request, "Invalid JSON body", 400)


@api.exception_handler(Exception)
def handle_unexpected_exception(request, exc: Exception):
    logger.exception("Unhandled API exception", exc_info=exc)
    message = str(exc) if settings.DEBUG else "An unexpected error occurred"
    return _error_response(request, message, 500)


api.add_router("/auth/", auth_router)
api.add_router("/admin", admin_api_router)
api.add_router("/wallet/", wallet_router)
api.add_router("/payouts/", payouts_router)
api.add_router("/subscriptions", subscriptions_router)
api.add_router("/notifications", notifications_router)
api.add_router("/api-keys/", api_keys_router)
api.add_router("", payments_router)
