from __future__ import annotations

from typing import TYPE_CHECKING

from django.http import HttpRequest

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.api_keys.models import APIKey


class AuthenticatedRequest(HttpRequest):
    """Typed Django request used by authenticated API operations."""

    auth: User
    auth_type: str | None
    api_key: APIKey | None
    auth_user: User | None


class AdminRequest(AuthenticatedRequest):
    """Typed request used by staff-only admin API operations."""

    auth: User
