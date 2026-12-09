from django.contrib import admin

from .models import (
    Subscription,
    SubscriptionCharge,
    SubscriptionProvider,
    SubscriptionReserve,
)


@admin.register(SubscriptionProvider)
class SubscriptionProviderAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "category", "status", "created_at")
    list_filter = ("category", "status")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        "provider",
        "user",
        "amount",
        "currency",
        "cycle",
        "next_due_date",
        "status",
    )
    list_filter = ("status", "cycle", "currency")
    search_fields = ("user__email", "provider__name", "plan_name")
    readonly_fields = ("created_at", "updated_at")


@admin.register(SubscriptionReserve)
class SubscriptionReserveAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "subscription",
        "amount",
        "currency",
        "status",
        "created_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("reference", "hold_reference", "subscription__user__email")
    readonly_fields = ("reference", "created_at", "released_at", "captured_at")


@admin.register(SubscriptionCharge)
class SubscriptionChargeAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "subscription",
        "amount",
        "currency",
        "status",
        "paid_from_wallet",
        "created_at",
    )
    list_filter = ("status", "currency", "paid_from_wallet")
    search_fields = ("reference", "subscription__user__email")
    readonly_fields = ("reference", "created_at", "updated_at")
