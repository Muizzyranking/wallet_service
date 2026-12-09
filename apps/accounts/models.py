import secrets
from typing import Any, ClassVar

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from apps.core.models import BaseModel


class UserManager(BaseUserManager["User"]):
    def _normalize_email(self, email: str) -> str:
        if not email:
            raise ValueError("An email address is required")
        return self.normalize_email(email).lower()

    def create_user(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "User":
        user = self.model(email=self._normalize_email(email), **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        email: str,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True")

        return self.create_user(email, password, **extra_fields)

    def get_by_natural_key(self, username: str | None):
        return self.get(email__iexact=username or "")


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True, db_index=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)

    objects: ClassVar[UserManager] = UserManager()  # type: ignore

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS: ClassVar[list[str]] = []

    class Meta:
        db_table = "users"
        ordering = ["-date_joined"]

    def __str__(self) -> str:
        return self.email

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def is_email_verified(self) -> bool:
        profile = getattr(self, "profile", None)
        return bool(profile and profile.email_verified_at)

    @property
    def has_google(self) -> bool:
        profile = getattr(self, "profile", None)
        return bool(profile and profile.google_id)

    @property
    def wallet_number(self) -> str | None:
        profile = getattr(self, "profile", None)
        return profile.wallet_number if profile else None


class UserProfile(BaseModel):
    class KycTier(models.IntegerChoices):
        TIER_0 = 0, "Unverified"
        TIER_1 = 1, "Basic"
        TIER_2 = 2, "Standard"
        TIER_3 = 3, "Enhanced"

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    google_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    wallet_number = models.CharField(max_length=13, unique=True, db_index=True)
    avatar = models.ImageField(upload_to="avatars/", null=True, blank=True)
    profile_picture = models.URLField(null=True, blank=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    kyc_tier = models.PositiveSmallIntegerField(choices=KycTier.choices, default=KycTier.TIER_0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_profiles"
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

    def __str__(self) -> str:
        return f"{self.user.email} - {self.wallet_number}"

    @staticmethod
    def generate_wallet_number() -> str:
        while True:
            wallet_number = f"{secrets.randbelow(10**13):013d}"
            if not UserProfile.objects.filter(wallet_number=wallet_number).exists():
                return wallet_number

    def save(self, *args, **kwargs):
        if not self.wallet_number:
            self.wallet_number = self.generate_wallet_number()
        super().save(*args, **kwargs)


class EmailVerificationToken(BaseModel):
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="email_verification_tokens"
    )
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "email_verification_tokens"
        ordering = ["-created_at"]

    @property
    def is_valid(self) -> bool:
        return self.used_at is None and self.expires_at > timezone.now()


class PasswordResetToken(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="password_reset_tokens")
    token_hash = models.CharField(max_length=64, unique=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "password_reset_tokens"
        ordering = ["-created_at"]

    @property
    def is_valid(self) -> bool:
        return self.used_at is None and self.expires_at > timezone.now()


class TwoFactorSettings(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="two_factor")
    secret = models.CharField(max_length=64, blank=True)
    enabled = models.BooleanField(default=False)
    recovery_codes = models.JSONField(default=list, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "two_factor_settings"

    def __str__(self) -> str:
        state = "enabled" if self.enabled else "disabled"
        return f"2FA for {self.user.email} ({state})"


class TransactionPIN(BaseModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="transaction_pin")
    pin_hash = models.CharField(max_length=255)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "transaction_pins"

    def __str__(self) -> str:
        return f"Transaction PIN for {self.user.email}"


class UserDevice(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    device_id = models.CharField(max_length=128)
    name = models.CharField(max_length=100, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "user_devices"
        constraints = [
            models.UniqueConstraint(fields=["user", "device_id"], name="unique_device_per_user")
        ]
        ordering = ["-last_seen_at"]

    def __str__(self) -> str:
        return f"{self.user.email} - {self.name or self.device_id}"
