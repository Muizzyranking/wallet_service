from ninja_jwt.authentication import JWTAuth

from apps.core.exceptions import Forbidden


class AdminJWTAuth(JWTAuth):
    """JWT authentication that requires a staff or superuser account."""

    def authenticate(self, request, token):
        user = super().authenticate(request, token)
        if user is not None and not (user.is_staff or user.is_superuser):
            raise Forbidden("Admin access required")
        return user


admin_auth = AdminJWTAuth()
