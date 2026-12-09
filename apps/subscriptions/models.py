from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.wallet.models import Currency


class ProviderStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    INACTIVE = "inactive", "Inactive"


class SubscriptionProvider(BaseModel):
    name = models.CharField(max_length=150)
    slug = models.SlugField(max_length=80, unique=True, db_index=True)
    category = models.CharField(max_length=50, blank=True)
    logo_url = models.URLField(blank=True)
    website = models.URLField(blank=True)
    status = models.CharField(
        max_length=20, choices=ProviderStatus.choices, default=ProviderStatus.ACTIVE
    )
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "subscription_providers"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


class BillingCycle(models.TextChoices):
    WEEKLY = "weekly", "Weekly"
    MONTHLY = "monthly", "Monthly"
    QUARTERLY = "quarterly", "Quarterly"
    YEARLY = "yearly", "Yearly"


class SubscriptionStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    PAUSED = "paused", "Paused"
    PAST_DUE = "past_due", "Past due"
    CANCELED = "canceled", "Canceled"


class Subscription(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="subscriptions",
    )
    provider = models.ForeignKey(
        SubscriptionProvider, on_delete=models.PROTECT, related_name="subscriptions"
    )
    plan_name = models.CharField(max_length=150, blank=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.NGN
    )
    cycle = models.CharField(
        max_length=20, choices=BillingCycle.choices, default=BillingCycle.MONTHLY
    )
    next_due_date = models.DateField(db_index=True)
    reminder_days = models.JSONField(default=list, blank=True)
    auto_reserve = models.BooleanField(default=True)
    reserve_days_before = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(
        max_length=20,
        choices=SubscriptionStatus.choices,
        default=SubscriptionStatus.ACTIVE,
    )
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "subscriptions"
        ordering = ["next_due_date"]

    def __str__(self) -> str:
        return f"{self.provider.name} - {self.amount} {self.currency} ({self.cycle})"


class ReserveStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    RELEASED = "released", "Released"
    CAPTURED = "captured", "Captured"


class SubscriptionReserve(BaseModel):
    subscription = models.ForeignKey(
        Subscription, on_delete=models.CASCADE, related_name="reserves"
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    hold_reference = models.CharField(max_length=100, blank=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20, choices=ReserveStatus.choices, default=ReserveStatus.ACTIVE
    )
    released_at = models.DateTimeField(null=True, blank=True)
    captured_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "subscription_reserves"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} ({self.status})"


class ChargeStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCEEDED = "succeeded", "Succeeded"
    FAILED = "failed", "Failed"


class SubscriptionCharge(BaseModel):
    subscription = models.ForeignKey(
        Subscription, on_delete=models.CASCADE, related_name="charges"
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20, choices=ChargeStatus.choices, default=ChargeStatus.PENDING
    )
    paid_from_wallet = models.BooleanField(default=False)
    transaction_reference = models.CharField(max_length=100, blank=True)
    failure_reason = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "subscription_charges"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} ({self.status})"
