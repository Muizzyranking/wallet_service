from uuid import UUID

from django.conf import settings
from django.http import HttpRequest
from ninja import File, Router, UploadedFile

from apps.core.auth import jwt_auth
from apps.core.ratelimit import rate_limit
from apps.core.types import AuthenticatedRequest
from config.schema import ApiResponse

from . import services
from .schemas import (
    AvatarDataSchema,
    ChangePasswordSchema,
    DeviceSchema,
    ForgotPasswordSchema,
    GoogleAuthSchema,
    LoginDataSchema,
    LoginSchema,
    LogoutSchema,
    MeDataSchema,
    MessageSchema,
    PinSchema,
    RefreshSchema,
    RegisterSchema,
    ResetPasswordSchema,
    TokenResponseSchema,
    TwoFactorCodeSchema,
    TwoFactorEnableDataSchema,
    TwoFactorSetupSchema,
    TwoFactorVerifySchema,
    VerifyEmailSchema,
)
from .serializers import serialize_user

router = Router(tags=["Auth"])


@router.post("/register", response=ApiResponse[TokenResponseSchema])
@rate_limit(
    scope="register",
    limit=settings.RATE_LIMIT_REGISTER,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def register(request: HttpRequest, payload: RegisterSchema):
    user = services.register_user(
        email=str(payload.email),
        password=payload.password,
        first_name=payload.first_name,
        last_name=payload.last_name,
        phone=payload.phone,
    )
    services.record_device(
        user,
        request,
        name=request.META.get("HTTP_X_DEVICE_NAME", ""),
    )
    tokens = services.issue_tokens(user)
    return {
        "message": "Account created. Please check your email to verify your address.",
        "data": tokens,
    }


@router.post("/login", response=ApiResponse[LoginDataSchema])
@rate_limit(
    scope="login",
    limit=settings.RATE_LIMIT_LOGIN,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def login(request: HttpRequest, payload: LoginSchema):
    user = services.authenticate_user(str(payload.email), payload.password)

    if services.is_two_factor_enabled(user):
        return {
            "message": "Two-factor authentication required",
            "data": {
                "requires_2fa": True,
                "challenge": services.create_two_factor_challenge(user),
            },
        }

    services.record_device(
        user,
        request,
        device_id=payload.device_id,
        name=payload.device_name,
    )
    tokens = services.issue_tokens(user)
    return {"message": "Signed in successfully", "data": tokens}


@router.post("/refresh", response=ApiResponse[TokenResponseSchema])
def refresh(request: HttpRequest, payload: RefreshSchema):
    tokens = services.refresh_tokens(payload.refresh)
    return {"message": "Token refreshed", "data": tokens}


@router.post("/logout", response=ApiResponse[MessageSchema])
def logout(request: HttpRequest, payload: LogoutSchema):
    services.logout(payload.refresh)
    return {"message": "Signed out successfully", "data": {"message": "Signed out"}}


@router.post("/google", response=ApiResponse[LoginDataSchema])
@rate_limit(
    scope="google",
    limit=settings.RATE_LIMIT_GOOGLE,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def google_login(request: HttpRequest, payload: GoogleAuthSchema):
    user, created = services.GoogleOAuthService().authenticate(
        payload.code,
        redirect_uri=payload.redirect_uri,
        code_verifier=payload.code_verifier,
    )

    if services.is_two_factor_enabled(user):
        return {
            "message": "Two-factor authentication required",
            "data": {
                "requires_2fa": True,
                "challenge": services.create_two_factor_challenge(user),
            },
        }

    services.record_device(
        user,
        request,
        device_id=payload.device_id,
        name=payload.device_name,
    )
    tokens = services.issue_tokens(user)
    message = "Account created with Google" if created else "Signed in with Google"
    return {"message": message, "data": tokens}


@router.post("/2fa/verify", response=ApiResponse[TokenResponseSchema])
@rate_limit(
    scope="2fa",
    limit=settings.RATE_LIMIT_LOGIN,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def verify_two_factor_login(request: HttpRequest, payload: TwoFactorVerifySchema):
    user = services.verify_two_factor_challenge(payload.challenge, payload.code)
    services.record_device(
        user,
        request,
        device_id=payload.device_id,
        name=payload.device_name,
    )
    tokens = services.issue_tokens(user)
    return {"message": "Signed in successfully", "data": tokens}


@router.get("/me", response=ApiResponse[MeDataSchema], auth=jwt_auth)
def me(request: AuthenticatedRequest):
    from apps.wallet.services import WalletService

    user = request.auth
    return {
        "message": "Profile fetched",
        "data": {
            "user": serialize_user(user),
            "wallets": WalletService.list_wallets(user),
        },
    }


@router.post(
    "/avatar",
    response=ApiResponse[AvatarDataSchema],
    auth=jwt_auth,
)
def upload_avatar(
    request: AuthenticatedRequest,
    avatar: File[UploadedFile],
):
    data = services.update_avatar(request.auth, avatar)
    return {"message": "Avatar updated", "data": data}


@router.delete(
    "/avatar",
    response=ApiResponse[AvatarDataSchema],
    auth=jwt_auth,
)
def delete_avatar(request: AuthenticatedRequest):
    data = services.remove_avatar(request.auth)
    return {"message": "Avatar removed", "data": data}


@router.post("/email/verify", response=ApiResponse[MessageSchema])
@rate_limit(
    scope="email-verify",
    limit=settings.RATE_LIMIT_EMAIL_VERIFY,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def verify_email(request: HttpRequest, payload: VerifyEmailSchema):
    services.verify_email(payload.token)
    return {
        "message": "Email verified successfully",
        "data": {"message": "Email verified"},
    }


@router.post("/email/resend", response=ApiResponse[MessageSchema], auth=jwt_auth)
@rate_limit(
    scope="email-resend",
    limit=settings.RATE_LIMIT_EMAIL_VERIFY,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
)
def resend_verification(request: AuthenticatedRequest):
    services.send_verification_email(request.auth)
    return {
        "message": "Verification email sent",
        "data": {"message": "Verification email sent"},
    }


@router.post("/password/forgot", response=ApiResponse[MessageSchema])
@rate_limit(
    scope="password-forgot",
    limit=settings.RATE_LIMIT_PASSWORD_RESET,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def forgot_password(request: HttpRequest, payload: ForgotPasswordSchema):
    services.request_password_reset(str(payload.email))
    return {
        "message": "If that email exists, a reset link has been sent.",
        "data": {"message": "Check your email"},
    }


@router.post("/password/reset", response=ApiResponse[MessageSchema])
@rate_limit(
    scope="password-reset",
    limit=settings.RATE_LIMIT_PASSWORD_RESET,
    window_seconds=settings.RATE_LIMIT_WINDOW_SECONDS,
    per="ip",
)
def reset_password(request: HttpRequest, payload: ResetPasswordSchema):
    services.reset_password(payload.token, payload.new_password)
    return {
        "message": "Password reset successfully",
        "data": {"message": "Password reset"},
    }


@router.post("/password/change", response=ApiResponse[MessageSchema], auth=jwt_auth)
def change_password(request: AuthenticatedRequest, payload: ChangePasswordSchema):
    services.change_password(
        request.auth, payload.current_password, payload.new_password
    )
    return {
        "message": "Password changed successfully",
        "data": {"message": "Password changed"},
    }


@router.post("/2fa/setup", response=ApiResponse[TwoFactorSetupSchema], auth=jwt_auth)
def setup_two_factor(request: AuthenticatedRequest):
    data = services.setup_two_factor(request.auth)
    return {"message": "Scan the QR code to continue", "data": data}


@router.post(
    "/2fa/enable",
    response=ApiResponse[TwoFactorEnableDataSchema],
    auth=jwt_auth,
)
def enable_two_factor(request: AuthenticatedRequest, payload: TwoFactorCodeSchema):
    codes = services.enable_two_factor(request.auth, payload.code)
    return {
        "message": "Two-factor authentication enabled",
        "data": {"recovery_codes": codes},
    }


@router.post("/2fa/disable", response=ApiResponse[MessageSchema], auth=jwt_auth)
def disable_two_factor(request: AuthenticatedRequest, payload: TwoFactorCodeSchema):
    services.disable_two_factor(request.auth, payload.code)
    return {
        "message": "Two-factor authentication disabled",
        "data": {"message": "Two-factor authentication disabled"},
    }


@router.post("/pin", response=ApiResponse[MessageSchema], auth=jwt_auth)
def set_transaction_pin(request: AuthenticatedRequest, payload: PinSchema):
    services.set_transaction_pin(request.auth, payload.pin)
    return {
        "message": "Transaction PIN set successfully",
        "data": {"message": "Transaction PIN set"},
    }


@router.get("/devices", response=ApiResponse[list[DeviceSchema]], auth=jwt_auth)
def list_devices(request: AuthenticatedRequest):
    devices = services.list_devices(request.auth)
    return {
        "message": "Devices fetched",
        "data": [
            {
                "id": device.pk,
                "device_id": device.device_id,
                "name": device.name,
                "ip_address": device.ip_address,
                "last_seen_at": device.last_seen_at,
                "created_at": device.created_at,
            }
            for device in devices
        ],
    }


@router.delete("/devices/{device_id}", response=ApiResponse[MessageSchema], auth=jwt_auth)
def revoke_device(request: AuthenticatedRequest, device_id: UUID):
    services.revoke_device(request.auth, device_id)
    return {
        "message": "Device revoked",
        "data": {"message": "Device revoked"},
    }
