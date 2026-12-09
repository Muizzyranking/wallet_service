from django.contrib import admin

from .models import (
    Hold,
    JournalEntry,
    LedgerAccount,
    LedgerLine,
    Transaction,
    Wallet,
    WebhookEvent,
)


class LedgerLineInline(admin.TabularInline):
    model = LedgerLine
    extra = 0
    can_delete = False
    readonly_fields = ("account", "direction", "amount", "currency", "created_at")


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ("user", "currency", "balance", "held", "available_balance", "updated_at")
    list_filter = ("currency",)
    search_fields = ("user__email", "user__profile__wallet_number")
    readonly_fields = ("balance", "held", "created_at", "updated_at")

    @admin.display(description="Available")
    def available_balance(self, obj):
        return obj.available_balance


@admin.register(LedgerAccount)
class LedgerAccountAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "account_type", "currency", "is_system", "created_at")
    list_filter = ("account_type", "currency", "is_system")
    search_fields = ("code", "name", "user__email")
    readonly_fields = ("code", "created_at")


@admin.register(JournalEntry)
class JournalEntryAdmin(admin.ModelAdmin):
    list_display = ("reference", "entry_type", "status", "created_by", "created_at")
    list_filter = ("entry_type", "status")
    search_fields = ("reference", "description", "created_by__email")
    readonly_fields = (
        "reference",
        "entry_type",
        "status",
        "description",
        "metadata",
        "idempotency_key",
        "created_by",
        "created_at",
    )
    inlines = [LedgerLineInline]


@admin.register(Hold)
class HoldAdmin(admin.ModelAdmin):
    list_display = ("reference", "wallet", "amount", "status", "reason", "expires_at", "created_at")
    list_filter = ("status", "wallet__currency")
    search_fields = ("reference", "wallet__user__email")
    readonly_fields = ("reference", "created_at", "updated_at", "released_at", "captured_at")


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "user",
        "transaction_type",
        "direction",
        "amount",
        "currency",
        "status",
        "created_at",
    )
    list_filter = ("transaction_type", "direction", "status", "currency")
    search_fields = ("reference", "user__email", "provider_reference")
    readonly_fields = (
        "reference",
        "user",
        "wallet",
        "journal_entry",
        "transaction_type",
        "direction",
        "amount",
        "currency",
        "status",
        "balance_after",
        "counterparty_user",
        "counterparty_wallet_number",
        "provider",
        "provider_reference",
        "authorization_url",
        "access_code",
        "description",
        "metadata",
        "created_at",
        "updated_at",
    )


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("provider", "event_type", "event_id", "signature_valid", "processed_at", "created_at")
    list_filter = ("provider", "event_type", "signature_valid")
    search_fields = ("event_id", "event_type")
    readonly_fields = ("payload", "created_at")
