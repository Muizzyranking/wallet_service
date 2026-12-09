from django.contrib import admin

from .models import (
    Biller,
    BillPayment,
    Merchant,
    PaymentIntent,
    PaymentLink,
    Refund,
)


@admin.register(Merchant)
class MerchantAdmin(admin.ModelAdmin):
    list_display = ("business_name", "slug", "user", "status", "fee_percent", "created_at")
    list_filter = ("status",)
    search_fields = ("business_name", "slug", "user__email")
    readonly_fields = ("slug", "created_at", "updated_at")


@admin.register(PaymentLink)
class PaymentLinkAdmin(admin.ModelAdmin):
    list_display = ("reference", "merchant", "amount", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("reference", "merchant__business_name")
    readonly_fields = ("reference", "created_at", "updated_at")


@admin.register(PaymentIntent)
class PaymentIntentAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "payer",
        "merchant",
        "amount",
        "fee",
        "currency",
        "status",
        "created_at",
    )
    list_filter = ("status", "currency")
    search_fields = ("reference", "payer__email", "merchant__business_name")
    readonly_fields = ("reference", "created_at", "paid_at")


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ("reference", "payment_intent", "amount", "currency", "status", "created_at")
    list_filter = ("status", "currency")
    search_fields = ("reference", "payment_intent__reference")
    readonly_fields = ("reference", "created_at", "updated_at")


@admin.register(Biller)
class BillerAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "category", "status", "created_at")
    list_filter = ("category", "status")
    search_fields = ("name", "slug")


@admin.register(BillPayment)
class BillPaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "user", "biller", "amount", "currency", "status", "created_at")
    list_filter = ("status", "currency", "biller")
    search_fields = ("reference", "user__email", "biller__name")
    readonly_fields = ("reference", "created_at", "updated_at")
