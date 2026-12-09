from django.contrib import admin

from .models import BankAccount, Withdrawal


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "bank_name",
        "account_number",
        "account_name",
        "currency",
        "is_default",
        "is_verified",
        "created_at",
    )
    list_filter = ("currency", "is_default", "is_verified")
    search_fields = ("user__email", "account_number", "account_name", "bank_name")
    readonly_fields = ("recipient_code", "created_at", "updated_at")


@admin.register(Withdrawal)
class WithdrawalAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "user",
        "amount",
        "currency",
        "status",
        "provider_reference",
        "created_at",
    )
    list_filter = ("status", "currency", "provider")
    search_fields = ("reference", "user__email", "provider_reference")
    readonly_fields = (
        "reference",
        "user",
        "wallet",
        "bank_account",
        "amount",
        "fee",
        "currency",
        "status",
        "provider",
        "provider_reference",
        "failure_reason",
        "metadata",
        "created_at",
        "updated_at",
        "processed_at",
    )
