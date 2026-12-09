import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.wallet.models import Currency, Wallet


class MerchantStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"


class Merchant(BaseModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="merchant"
    )
    business_name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, db_index=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=32, blank=True)
    logo_url = models.URLField(blank=True)
    status = models.CharField(
        max_length=20, choices=MerchantStatus.choices, default=MerchantStatus.ACTIVE
    )
    settlement_wallet = models.ForeignKey(
        Wallet, on_delete=models.PROTECT, related_name="merchant_settlements"
    )
    fee_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal("0.00")
    )
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "merchants"
        ordering = ["business_name"]

    def __str__(self) -> str:
        return f"{self.business_name} ({self.slug})"


class PaymentLinkStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    PAID = "paid", "Paid"
    EXPIRED = "expired", "Expired"
    CANCELED = "canceled", "Canceled"


class PaymentLink(BaseModel):
    merchant = models.ForeignKey(
        Merchant, on_delete=models.CASCADE, related_name="payment_links"
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    description = models.CharField(max_length=255, blank=True)
    status = models.CharField(
        max_length=20,
        choices=PaymentLinkStatus.choices,
        default=PaymentLinkStatus.ACTIVE,
    )
    single_use = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payment_links"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} {self.currency}"


class PaymentIntentStatus(models.TextChoices):
    CREATED = "created", "Created"
    REQUIRES_CONFIRMATION = "requires_confirmation", "Requires confirmation"
    PROCESSING = "processing", "Processing"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"
    CANCELED = "canceled", "Canceled"


class PaymentIntent(BaseModel):
    payer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="payment_intents",
    )
    merchant = models.ForeignKey(
        Merchant, on_delete=models.PROTECT, related_name="payment_intents"
    )
    payment_link = models.ForeignKey(
        PaymentLink,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="intents",
    )
    payer_id: int
    merchant_id: uuid.UUID
    payment_link_id: uuid.UUID | None
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    fee = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=30,
        choices=PaymentIntentStatus.choices,
        default=PaymentIntentStatus.CREATED,
    )
    description = models.CharField(max_length=255, blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payment_intents"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} {self.currency} ({self.status})"


class RefundStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class Refund(BaseModel):
    payment_intent = models.ForeignKey(
        PaymentIntent, on_delete=models.PROTECT, related_name="refunds"
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20, choices=RefundStatus.choices, default=RefundStatus.PENDING
    )
    reason = models.CharField(max_length=255, blank=True)
    provider_reference = models.CharField(max_length=100, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "refunds"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} ({self.status})"


class BillerStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"


class Biller(BaseModel):
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, db_index=True)
    category = models.CharField(max_length=50, db_index=True)
    logo_url = models.URLField(blank=True)
    status = models.CharField(
        max_length=20, choices=BillerStatus.choices, default=BillerStatus.ACTIVE
    )
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "billers"
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.category})"


class BillPaymentStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PROCESSING = "processing", "Processing"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"
    REVERSED = "reversed", "Reversed"


class BillPayment(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bill_payments"
    )
    biller = models.ForeignKey(
        Biller, on_delete=models.PROTECT, related_name="payments"
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20,
        choices=BillPaymentStatus.choices,
        default=BillPaymentStatus.PENDING,
    )
    provider = models.CharField(max_length=50, default="stub")
    provider_reference = models.CharField(max_length=100, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "bill_payments"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.biller.name} ({self.status})"
