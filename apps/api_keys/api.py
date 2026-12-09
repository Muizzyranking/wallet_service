import logging

from ninja import Router

from apps.core.auth import jwt_auth
from apps.core.types import AuthenticatedRequest
from config.schema import ApiResponse

from .schemas import (
    APIKeyInfoSchema,
    APIKeyResponseSchema,
    CreateAPIKeySchema,
    MessageSchema,
    RevokeAPIKeySchema,
    RolloverAPIKeySchema,
)
from .services import APIKeyService

logger = logging.getLogger(__name__)

router = Router(tags=["API Keys"])


@router.post("/create", response=ApiResponse[APIKeyResponseSchema], auth=jwt_auth)
def create_api_key(request: AuthenticatedRequest, payload: CreateAPIKeySchema):
    api_key, plain_key = APIKeyService.create_api_key(
        user=request.auth,
        name=payload.name,
        permissions=payload.permissions,
        expiry=payload.expiry,
    )
    return {
        "message": "API key created",
        "data": {
            "api_key": plain_key,
            "expires_at": api_key.expires_at,
            "name": api_key.name,
            "permissions": api_key.permissions,
        },
    }


@router.post("/rollover", response=ApiResponse[APIKeyResponseSchema], auth=jwt_auth)
def rollover_api_key(request: AuthenticatedRequest, payload: RolloverAPIKeySchema):
    new_key, plain_key = APIKeyService.rollover_api_key(
        user=request.auth,
        expired_key_id=payload.expired_key_id,
        new_expiry=payload.expiry,
    )
    return {
        "message": "API key rolled over",
        "data": {
            "api_key": plain_key,
            "expires_at": new_key.expires_at,
            "name": new_key.name,
            "permissions": new_key.permissions,
        },
    }


@router.get("/list", response=ApiResponse[list[APIKeyInfoSchema]], auth=jwt_auth)
def list_api_keys(request: AuthenticatedRequest):
    keys = APIKeyService.list_user_keys(request.auth)
    return {
        "message": "API keys fetched",
        "data": [
            {
                "id": key.pk,
                "name": key.name,
                "prefix": key.prefix,
                "permissions": key.permissions,
                "expires_at": key.expires_at,
                "is_revoked": key.is_revoked,
                "is_expired": key.is_expired,
                "is_active": key.is_active,
                "created_at": key.created_at,
                "last_used_at": key.last_used_at,
            }
            for key in keys
        ],
    }


@router.post("/revoke", response=ApiResponse[MessageSchema], auth=jwt_auth)
def revoke_api_key(request: AuthenticatedRequest, payload: RevokeAPIKeySchema):
    APIKeyService.revoke_api_key(user=request.auth, key_id=payload.key_id)
    return {
        "message": "API key revoked successfully",
        "data": {"message": "API key revoked successfully"},
    }
