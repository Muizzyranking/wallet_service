from datetime import datetime
from uuid import UUID

from ninja import Schema
from pydantic import EmailStr, Field


class UserSchema(Schema):
    id: int
    email: str
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    wallet_number: str | None = None
    profile_picture: str | None = None
    email_verified: bool = False
    kyc_tier: int = 0
    created_at: datetime


class AvatarDataSchema(Schema):
    profile_picture: str


class WalletSummarySchema(Schema):
    id: UUID
    currency: str
    balance: int
    available_balance: int
    held: int


class TokenResponseSchema(Schema):
    access: str
    refresh: str
    token_type: str = "Bearer"
    user: UserSchema


class LoginDataSchema(Schema):
    requires_2fa: bool = False
    challenge: str | None = None
    access: str | None = None
    refresh: str | None = None
    token_type: str = "Bearer"
    user: UserSchema | None = None


class MeDataSchema(Schema):
    user: UserSchema
    wallets: list[WalletSummarySchema]


class RegisterSchema(Schema):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    first_name: str = Field(default="", max_length=150)
    last_name: str = Field(default="", max_length=150)
    phone: str = Field(default="", max_length=32)


class LoginSchema(Schema):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    device_id: str | None = Field(default=None, max_length=128)
    device_name: str | None = Field(default=None, max_length=100)


class GoogleAuthSchema(Schema):
    code: str = Field(min_length=1)
    redirect_uri: str | None = None
    code_verifier: str | None = None
    device_id: str | None = Field(default=None, max_length=128)
    device_name: str | None = Field(default=None, max_length=100)


class RefreshSchema(Schema):
    refresh: str = Field(min_length=1)


class LogoutSchema(Schema):
    refresh: str = Field(min_length=1)


class VerifyEmailSchema(Schema):
    token: str = Field(min_length=1)


class ForgotPasswordSchema(Schema):
    email: EmailStr


class ResetPasswordSchema(Schema):
    token: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


class ChangePasswordSchema(Schema):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class TwoFactorSetupSchema(Schema):
    secret: str
    otpauth_url: str
    qr_code: str


class TwoFactorCodeSchema(Schema):
    code: str = Field(min_length=6, max_length=10)


class TwoFactorVerifySchema(Schema):
    challenge: str = Field(min_length=1)
    code: str = Field(min_length=6, max_length=10)
    device_id: str | None = Field(default=None, max_length=128)
    device_name: str | None = Field(default=None, max_length=100)


class TwoFactorEnableDataSchema(Schema):
    recovery_codes: list[str]


class PinSchema(Schema):
    pin: str = Field(min_length=4, max_length=6)


class DeviceSchema(Schema):
    id: UUID
    device_id: str
    name: str = ""
    ip_address: str | None = None
    last_seen_at: datetime
    created_at: datetime


class MessageSchema(Schema):
    message: str = "Request processed successfully"
