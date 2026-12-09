from datetime import datetime
from uuid import UUID

from ninja import Schema
from pydantic import ConfigDict, Field


class CreateAPIKeySchema(Schema):
    name: str = Field(..., json_schema_extra={"example": "wallet-service"})
    permissions: list[str] = Field(
        ..., json_schema_extra={"example": ["deposit", "transfer", "read"]}
    )
    expiry: str = Field(..., json_schema_extra={"example": "1M"})


class APIKeyResponseSchema(Schema):
    api_key: str
    expires_at: datetime
    name: str
    permissions: list[str]


class APIKeyInfoSchema(Schema):
    """Schema for listing API keys (without showing the actual key)"""

    id: UUID
    name: str
    prefix: str
    permissions: list[str]
    expires_at: datetime
    is_revoked: bool
    is_expired: bool
    is_active: bool
    created_at: datetime
    last_used_at: datetime | None = None


class RolloverAPIKeySchema(Schema):
    """Schema for rolling over an expired API key"""

    expired_key_id: UUID
    expiry: str  # 1H, 1D, 1M, 1Y

    model_config = ConfigDict(
        json_schema_extra={"example": {"expired_key_id": "123", "expiry": "1M"}}
    )


class RevokeAPIKeySchema(Schema):
    """Schema for revoking an API key"""

    key_id: UUID


class MessageSchema(Schema):
    """Generic message response"""

    message: str
