import logging
from typing import cast

from django.http import HttpRequest
from ninja.security import APIKeyHeader

from apps.accounts.models import User
from apps.core.exceptions import Forbidden
from apps.core.types import AuthenticatedRequest

from .services import APIKeyService

logger = logging.getLogger(__name__)


class APIKeyAuth(APIKeyHeader):
    """API key authentication with an optional required scope."""

    param_name = "x-api-key"

    def __init__(self, required_permission: str | None = None) -> None:
        self.required_permission = required_permission
        super().__init__()

    def authenticate(self, request: HttpRequest, key: str | None) -> User | None:
        if not key:
            return None

        api_key = APIKeyService.validate_api_key(key)
        if not api_key:
            return None

        typed_request = cast(AuthenticatedRequest, request)
        typed_request.auth_type = "api_key"
        typed_request.api_key = api_key
        typed_request.auth_user = api_key.user

        if (
            self.required_permission is not None
            and self.required_permission not in (api_key.permissions or [])
        ):
            raise Forbidden(
                f"API key requires the '{self.required_permission}' permission"
            )

        return api_key.user
