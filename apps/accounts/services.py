import base64
import hashlib
import io
import ipaddress
import logging
import secrets
from datetime import timedelta
from typing import Any, cast
from uuid import UUID

import httpx
import pyotp
import qrcode
from django.conf import settings
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from ninja_jwt.exceptions import TokenError
from ninja_jwt.tokens import RefreshToken
from PIL import Image, UnidentifiedImageError
from pyotp.totp import TOTP

from apps.core.email import EmailService
from apps.core.exceptions import APIException, Conflict, Forbidden, Unauthorized
from apps.core.ratelimit import get_client_ip

from .models import (
    EmailVerificationToken,
    PasswordResetToken,
    TransactionPIN,
    TwoFactorSettings,
    User,
    UserDevice,
    UserProfile,
)
from .serializers import get_avatar_url, serialize_user

logger = logging.getLogger(__name__)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_token(model, user: User, ttl: timedelta) -> str:
    token = secrets.token_urlsafe(32)
    model.objects.create(
        user=user,
        token_hash=_hash_token(token),
        expires_at=timezone.now() + ttl,
    )
    return token


def _token_user(model, token: str) -> Any:
    try:
        record = model.objects.select_related("user").get(token_hash=_hash_token(token))
    except model.DoesNotExist as exc:
        raise APIException("This link is invalid or has expired", 400) from exc

    if not record.is_valid:
        raise APIException("This link is invalid or has expired", 400)

    return record


def issue_tokens(user: User) -> dict[str, Any]:
    refresh: Any = RefreshToken.for_user(user)
    refresh["email"] = user.email
    return {
        "access": str(refresh.access_token),
        "refresh": str(refresh),
        "token_type": "Bearer",
        "user": serialize_user(user),
    }


def record_device(
    user: User,
    request=None,
    *,
    device_id: str | None = None,
    name: str | None = None,
) -> UserDevice | None:
    if request is None and not device_id:
        return None

    user_agent = ""
    ip_address = None
    if request is not None:
        user_agent = request.META.get("HTTP_USER_AGENT", "")[:2000]
        candidate_ip = get_client_ip(request)
        try:
            ip_address = str(ipaddress.ip_address(candidate_ip))
        except ValueError:
            ip_address = None

    if not device_id:
        fingerprint = f"{user_agent}|{ip_address}".encode()
        device_id = hashlib.sha256(fingerprint).hexdigest()[:32]

    device, _ = UserDevice.objects.update_or_create(
        user=user,
        device_id=device_id,
        defaults={
            "name": (name or "")[:100],
            "user_agent": user_agent,
            "ip_address": ip_address,
            "last_seen_at": timezone.now(),
            "revoked_at": None,
        },
    )
    return device


def update_avatar(user: User, uploaded: UploadedFile) -> dict[str, Any]:
    max_bytes = 5 * 1024 * 1024
    if uploaded.size and uploaded.size > max_bytes:
        raise APIException("Avatar must be 5 MB or smaller", 400)
    if uploaded.content_type not in {"image/jpeg", "image/png", "image/webp"}:
        raise APIException("Avatar must be a JPEG, PNG, or WebP image", 400)

    try:
        image = Image.open(uploaded)
        image.verify()
        uploaded.seek(0)
    except (UnidentifiedImageError, OSError) as exc:
        raise APIException("Avatar is not a valid image", 400) from exc

    profile, _ = UserProfile.objects.get_or_create(user=user)
    if profile.avatar:
        profile.avatar.delete(save=False)
    profile.avatar.save(uploaded.name or "avatar", uploaded, save=False)
    profile.save(update_fields=["avatar", "updated_at"])
    return {"profile_picture": get_avatar_url(user, profile)}


def remove_avatar(user: User) -> dict[str, Any]:
    profile, _ = UserProfile.objects.get_or_create(user=user)
    if profile.avatar:
        profile.avatar.delete(save=False)
        profile.avatar = None
        profile.save(update_fields=["avatar", "updated_at"])
    return {"profile_picture": get_avatar_url(user, profile)}


def list_devices(user: User) -> list[UserDevice]:
    return list(UserDevice.objects.filter(user=user, revoked_at__isnull=True))


def revoke_device(user: User, device_id: UUID) -> None:
    updated = UserDevice.objects.filter(user=user, id=device_id, revoked_at__isnull=True).update(
        revoked_at=timezone.now()
    )
    if not updated:
        raise APIException("Device not found", 404)


def register_user(
    *,
    email: str,
    password: str,
    first_name: str = "",
    last_name: str = "",
    phone: str = "",
) -> User:
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        raise Conflict("An account with this email already exists")

    try:
        password_validation.validate_password(password)
    except ValidationError as exc:
        raise APIException(
            "Password is not strong enough",
            400,
            errors=[{"field": "password", "message": message} for message in exc.messages],
        ) from exc

    user = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name.strip(),
        last_name=last_name.strip(),
        phone=phone.strip(),
    )
    send_verification_email(user)
    return user


def authenticate_user(email: str, password: str) -> User:
    authenticated = authenticate(username=email.strip().lower(), password=password)
    if authenticated is None:
        existing = User.objects.filter(email__iexact=email.strip()).first()
        if existing is not None and not existing.has_usable_password():
            raise APIException(
                "This account uses Google sign-in. Please continue with Google.",
                400,
            )
        raise Unauthorized("Invalid email or password")

    user = cast(User, authenticated)
    if not user.is_active:
        raise Forbidden("This account is disabled")

    return user


def send_verification_email(user: User) -> None:
    EmailVerificationToken.objects.filter(user=user, used_at__isnull=True).update(
        used_at=timezone.now()
    )
    token = _create_token(EmailVerificationToken, user, timedelta(hours=24))
    EmailService.send_verification_email(user, token)


def verify_email(token: str) -> User:
    record = _token_user(EmailVerificationToken, token)
    user = record.user

    with transaction.atomic():
        record.used_at = timezone.now()
        record.save(update_fields=["used_at"])

        profile, _ = UserProfile.objects.get_or_create(user=user)
        if profile.email_verified_at is None:
            profile.email_verified_at = timezone.now()
            profile.save(update_fields=["email_verified_at", "updated_at"])

    EmailService.send_welcome_email(user)
    return user


def request_password_reset(email: str) -> None:
    user = User.objects.filter(email__iexact=email.strip()).first()
    if user is None:
        return

    if not user.has_usable_password():
        EmailService.send_google_account_email(user)
        return

    PasswordResetToken.objects.filter(user=user, used_at__isnull=True).update(
        used_at=timezone.now()
    )
    token = _create_token(PasswordResetToken, user, timedelta(minutes=30))
    EmailService.send_password_reset_email(user, token)


def reset_password(token: str, new_password: str) -> User:
    record = _token_user(PasswordResetToken, token)
    user = record.user

    try:
        password_validation.validate_password(new_password, user=user)
    except ValidationError as exc:
        raise APIException(
            "Password is not strong enough",
            400,
            errors=[{"field": "password", "message": message} for message in exc.messages],
        ) from exc

    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        record.used_at = timezone.now()
        record.save(update_fields=["used_at"])
        _blacklist_user_tokens(user)

    EmailService.send_security_alert_email(
        user,
        "Your password was changed",
        "Your password was changed successfully. If this was not you, contact support immediately.",
    )
    return user


def change_password(user: User, current_password: str, new_password: str) -> None:
    if not user.check_password(current_password):
        raise APIException("Current password is incorrect", 400)
    try:
        password_validation.validate_password(new_password, user=user)
    except ValidationError as exc:
        raise APIException(
            "Password is not strong enough",
            400,
            errors=[{"field": "password", "message": message} for message in exc.messages],
        ) from exc

    user.set_password(new_password)
    user.save(update_fields=["password"])
    _blacklist_user_tokens(user)
    EmailService.send_security_alert_email(
        user,
        "Your password was changed",
        "Your password was changed successfully. If this was not you, contact support immediately.",
    )


def _blacklist_user_tokens(user: User) -> None:
    try:
        from ninja_jwt.token_blacklist.models import BlacklistedToken, OutstandingToken

        for outstanding in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=outstanding)
    except Exception:  # noqa: BLE001 - blacklist table may not exist yet
        logger.warning("Could not blacklist tokens for %s", user.email, exc_info=True)


def refresh_tokens(refresh_token: str) -> dict[str, Any]:
    try:
        token: Any = RefreshToken(refresh_token)
    except TokenError as exc:
        raise Unauthorized("Invalid or expired refresh token") from exc

    user_id = token.get("user_id")
    user = User.objects.filter(id=user_id).first()
    if user is None or not user.is_active:
        raise Unauthorized("Invalid or expired refresh token")

    if settings.NINJA_JWT.get("ROTATE_REFRESH_TOKENS", True):
        try:
            token.blacklist()
        except Exception:  # noqa: BLE001
            logger.warning("Could not blacklist refresh token", exc_info=True)
        return issue_tokens(user)

    return {
        "access": str(token.access_token),
        "refresh": refresh_token,
        "token_type": "Bearer",
        "user": serialize_user(user),
    }


def logout(refresh_token: str) -> None:
    try:
        RefreshToken(refresh_token).blacklist()
    except Exception:  # noqa: BLE001 - logout should be idempotent
        return


# ---------------------------------------------------------------------------
# Google
# ---------------------------------------------------------------------------
class GoogleOAuthService:
    def __init__(self) -> None:
        self.client_id = settings.GOOGLE_CLIENT_ID
        self.client_secret = settings.GOOGLE_CLIENT_SECRET
        self.redirect_uri = settings.GOOGLE_REDIRECT_URI
        self.token_url = "https://oauth2.googleapis.com/token"
        self.user_info_url = "https://www.googleapis.com/oauth2/v2/userinfo"

    def exchange_code(
        self,
        code: str,
        *,
        redirect_uri: str | None = None,
        code_verifier: str | None = None,
    ) -> dict[str, Any]:
        if not self.client_id or not self.client_secret:
            raise APIException("Google sign-in is not configured", 503)

        payload = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": redirect_uri or self.redirect_uri,
            "grant_type": "authorization_code",
        }
        if code_verifier:
            payload["code_verifier"] = code_verifier

        try:
            with httpx.Client(timeout=15) as client:
                response = client.post(self.token_url, data=payload)
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.warning("Google code exchange failed: %s", exc)
            raise APIException("Google sign-in failed. Please try again.", 400) from exc

    def get_user_info(self, access_token: str) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=15) as client:
                response = client.get(
                    self.user_info_url,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError as exc:
            logger.warning("Google userinfo request failed: %s", exc)
            raise APIException("Could not read your Google profile", 400) from exc

    def verify_id_token(self, token: str) -> dict[str, Any]:
        try:
            return id_token.verify_oauth2_token(token, google_requests.Request(), self.client_id)
        except ValueError as exc:
            raise APIException(f"Invalid Google token: {exc}", 400) from exc

    def authenticate(
        self,
        code: str,
        *,
        redirect_uri: str | None = None,
        code_verifier: str | None = None,
    ) -> tuple[User, bool]:
        token_data = self.exchange_code(
            code, redirect_uri=redirect_uri, code_verifier=code_verifier
        )

        id_token_value = token_data.get("id_token")
        if id_token_value:
            info = self.verify_id_token(id_token_value)
        else:
            access_token = token_data.get("access_token")
            if not access_token:
                raise APIException("Google did not return an access token", 400)
            info = self.get_user_info(access_token)

        if not info.get("email") or not info.get("email_verified", False):
            raise APIException("Your Google email address is not verified", 400)

        return self._get_or_create_user(info)

    def _get_or_create_user(self, info: dict[str, Any]) -> tuple[User, bool]:
        email = info["email"].strip().lower()
        google_id = str(info.get("sub") or info.get("id") or "")
        if not google_id:
            raise APIException("Google did not return an account id", 400)

        profile = UserProfile.objects.select_related("user").filter(google_id=google_id).first()
        if profile is not None:
            self._update_google_profile(profile, info)
            return profile.user, False

        user = User.objects.filter(email__iexact=email).first()
        if user is not None:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            if profile.google_id and profile.google_id != google_id:
                raise Conflict("This email is already linked to a different Google account")
            profile.google_id = google_id
            self._update_google_profile(profile, info)
            return user, False

        user = User.objects.create_user(
            email=email,
            password=None,
            first_name=info.get("given_name", "") or "",
            last_name=info.get("family_name", "") or "",
        )
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.google_id = google_id
        self._update_google_profile(profile, info)
        EmailService.send_welcome_email(user)
        return user, True

    @staticmethod
    def _update_google_profile(profile: UserProfile, info: dict[str, Any]) -> None:
        profile.profile_picture = info.get("picture") or profile.profile_picture
        if profile.email_verified_at is None:
            profile.email_verified_at = timezone.now()
        profile.save(
            update_fields=[
                "google_id",
                "profile_picture",
                "email_verified_at",
                "updated_at",
            ]
        )


# ---------------------------------------------------------------------------
# Two-factor authentication
# ---------------------------------------------------------------------------
def _hash_recovery_code(code: str) -> str:
    return hashlib.sha256(code.upper().encode("utf-8")).hexdigest()


def setup_two_factor(user: User) -> dict[str, Any]:
    settings_obj, _ = TwoFactorSettings.objects.get_or_create(user=user)
    if settings_obj.enabled:
        raise Conflict("Two-factor authentication is already enabled")

    secret = pyotp.random_base32()
    settings_obj.secret = secret
    settings_obj.enabled = False
    settings_obj.save(update_fields=["secret", "enabled", "updated_at"])

    otpauth_url = TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.PROJECT_NAME)

    image = qrcode.make(otpauth_url)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")

    return {
        "secret": secret,
        "otpauth_url": otpauth_url,
        "qr_code": f"data:image/png;base64,{encoded}",
    }


def enable_two_factor(user: User, code: str) -> list[str]:
    settings_obj = TwoFactorSettings.objects.filter(user=user).first()
    if settings_obj is None or not settings_obj.secret:
        raise APIException("Start two-factor setup first", 400)
    if settings_obj.enabled:
        raise Conflict("Two-factor authentication is already enabled")
    if not TOTP(settings_obj.secret).verify(code, valid_window=1):
        raise APIException("Invalid authentication code", 400)

    recovery_codes = [secrets.token_hex(4).upper() for _ in range(10)]
    settings_obj.recovery_codes = [_hash_recovery_code(code) for code in recovery_codes]
    settings_obj.enabled = True
    settings_obj.confirmed_at = timezone.now()
    settings_obj.save(
        update_fields=[
            "recovery_codes",
            "enabled",
            "confirmed_at",
            "updated_at",
        ]
    )
    return recovery_codes


def verify_two_factor(user: User, code: str) -> bool:
    settings_obj = TwoFactorSettings.objects.filter(user=user).first()
    if settings_obj is None or not settings_obj.enabled:
        return True

    if TOTP(settings_obj.secret).verify(code, valid_window=1):
        return True

    hashed = _hash_recovery_code(code)
    if hashed in settings_obj.recovery_codes:
        settings_obj.recovery_codes = [
            item for item in settings_obj.recovery_codes if item != hashed
        ]
        settings_obj.save(update_fields=["recovery_codes", "updated_at"])
        return True

    return False


def disable_two_factor(user: User, code: str) -> None:
    settings_obj = TwoFactorSettings.objects.filter(user=user).first()
    if settings_obj is None or not settings_obj.enabled:
        raise APIException("Two-factor authentication is not enabled", 400)
    if not verify_two_factor(user, code):
        raise APIException("Invalid authentication code", 400)

    settings_obj.enabled = False
    settings_obj.secret = ""
    settings_obj.recovery_codes = []
    settings_obj.confirmed_at = None
    settings_obj.save(
        update_fields=[
            "enabled",
            "secret",
            "recovery_codes",
            "confirmed_at",
            "updated_at",
        ]
    )


def is_two_factor_enabled(user: User) -> bool:
    return TwoFactorSettings.objects.filter(user=user, enabled=True).exists()


def create_two_factor_challenge(user: User) -> str:
    return signing.dumps({"user_id": user.pk}, salt="2fa-login")


def verify_two_factor_challenge(challenge: str, code: str) -> User:
    try:
        data = signing.loads(challenge, salt="2fa-login", max_age=300)
    except signing.BadSignature as exc:
        raise Unauthorized("Two-factor challenge is invalid or has expired") from exc

    user = User.objects.filter(id=data.get("user_id"), is_active=True).first()
    if user is None:
        raise Unauthorized("Two-factor challenge is invalid or has expired")
    if not verify_two_factor(user, code):
        raise APIException("Invalid authentication code", 400)
    return user


# ---------------------------------------------------------------------------
# Transaction PIN
# ---------------------------------------------------------------------------
def set_transaction_pin(user: User, pin: str) -> None:
    if not pin.isdigit() or not 4 <= len(pin) <= 6:
        raise APIException("PIN must be 4 to 6 digits", 400)
    TransactionPIN.objects.update_or_create(
        user=user,
        defaults={
            "pin_hash": make_password(pin),
            "failed_attempts": 0,
            "locked_until": None,
        },
    )


def has_transaction_pin(user: User) -> bool:
    return TransactionPIN.objects.filter(user=user).exists()


def verify_transaction_pin(user: User, pin: str) -> None:
    record = TransactionPIN.objects.filter(user=user).first()
    if record is None:
        return

    now = timezone.now()
    if record.locked_until and record.locked_until > now:
        raise Forbidden("Transaction PIN is temporarily locked. Try again later.")

    if check_password(pin, record.pin_hash):
        if record.failed_attempts or record.locked_until:
            record.failed_attempts = 0
            record.locked_until = None
            record.save(update_fields=["failed_attempts", "locked_until", "updated_at"])
        return

    record.failed_attempts += 1
    if record.failed_attempts >= 5:
        record.locked_until = now + timedelta(minutes=15)
        record.failed_attempts = 0
    record.save(update_fields=["failed_attempts", "locked_until", "updated_at"])
    raise Forbidden("Incorrect transaction PIN")


def require_transaction_pin(user: User, pin: str | None) -> None:
    if not has_transaction_pin(user):
        return
    if not pin:
        raise APIException("Transaction PIN is required", 400)
    verify_transaction_pin(user, pin)
