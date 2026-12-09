import hashlib
from typing import Any

from apps.accounts.models import User, UserProfile


def gravatar_url(email: str, size: int = 200) -> str:
    digest = hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()
    return f"https://www.gravatar.com/avatar/{digest}?d=identicon&s={size}"


def get_avatar_url(user: User, profile: UserProfile | None = None) -> str:
    profile = profile or getattr(user, "profile", None)
    if profile is not None:
        if profile.avatar:
            try:
                return profile.avatar.url
            except ValueError:
                pass
        if profile.profile_picture:
            return profile.profile_picture
    return gravatar_url(user.email)


def serialize_user(user: User) -> dict[str, Any]:
    profile = getattr(user, "profile", None)
    return {
        "id": user.pk,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "wallet_number": profile.wallet_number if profile else None,
        "profile_picture": get_avatar_url(user, profile),
        "email_verified": bool(profile and profile.email_verified_at),
        "kyc_tier": profile.kyc_tier if profile else 0,
        "created_at": user.date_joined,
    }
