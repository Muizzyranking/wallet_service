from ninja_jwt.authentication import JWTAuth

from apps.api_keys.authentication import APIKeyAuth

jwt_auth = JWTAuth()


def jwt_or_api_key(permission: str) -> list[JWTAuth | APIKeyAuth]:
    return [jwt_auth, APIKeyAuth(required_permission=permission)]
