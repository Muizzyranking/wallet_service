from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    EmailVerificationToken,
    PasswordResetToken,
    TransactionPIN,
    TwoFactorSettings,
    User,
    UserDevice,
    UserProfile,
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = (
        "email",
        "first_name",
        "last_name",
        "is_active",
        "is_staff",
        "date_joined",
    )
    list_filter = ("is_active", "is_staff", "is_superuser", "profile__kyc_tier")
    search_fields = ("email", "first_name", "last_name", "phone")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("first_name", "last_name", "phone")}),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "email",
                    "password1",
                    "password2",
                    "is_staff",
                    "is_superuser",
                ),
            },
        ),
    )


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "wallet_number",
        "kyc_tier",
        "email_verified_at",
        "created_at",
    )
    search_fields = ("user__email", "wallet_number", "google_id")
    list_filter = ("kyc_tier",)
    readonly_fields = ("wallet_number", "created_at", "updated_at")


@admin.register(EmailVerificationToken)
class EmailVerificationTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "expires_at", "used_at", "created_at")
    search_fields = ("user__email",)
    readonly_fields = ("token_hash", "created_at")


@admin.register(PasswordResetToken)
class PasswordResetTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "expires_at", "used_at", "created_at")
    search_fields = ("user__email",)
    readonly_fields = ("token_hash", "created_at")


@admin.register(TwoFactorSettings)
class TwoFactorSettingsAdmin(admin.ModelAdmin):
    list_display = ("user", "enabled", "confirmed_at", "updated_at")
    search_fields = ("user__email",)
    readonly_fields = ("secret", "recovery_codes", "created_at", "updated_at")


@admin.register(TransactionPIN)
class TransactionPINAdmin(admin.ModelAdmin):
    list_display = ("user", "failed_attempts", "locked_until", "updated_at")
    search_fields = ("user__email",)
    readonly_fields = ("pin_hash",)


@admin.register(UserDevice)
class UserDeviceAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "ip_address", "last_seen_at", "revoked_at")
    search_fields = ("user__email", "device_id", "name")
    list_filter = ("revoked_at",)
    readonly_fields = ("device_id", "user_agent", "created_at")
