import uuid

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel
from apps.wallet.models import Currency, Wallet


class BankAccount(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bank_accounts"
    )
    bank_code = models.CharField(max_length=20)
    bank_name = models.CharField(max_length=150)
    account_number = models.CharField(max_length=32)
    account_name = models.CharField(max_length=150)
    recipient_code = models.CharField(max_length=100, blank=True, db_index=True)
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.NGN
    )
    is_default = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "bank_accounts"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "bank_code", "account_number", "currency"],
                name="unique_bank_account_per_user",
            )
        ]
        ordering = ["-is_default", "-created_at"]

    def __str__(self) -> str:
        return f"{self.bank_name} - {self.account_number} ({self.user.email})"


class WithdrawalStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    PROCESSING = "processing", "Processing"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    REVERSED = "reversed", "Reversed"


class Withdrawal(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="withdrawals"
    )
    user_id: int
    wallet = models.ForeignKey(
        Wallet, on_delete=models.PROTECT, related_name="withdrawals"
    )
    wallet_id: uuid.UUID
    bank_account = models.ForeignKey(
        BankAccount, on_delete=models.PROTECT, related_name="withdrawals"
    )
    bank_account_id: uuid.UUID
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    fee = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20, choices=WithdrawalStatus.choices, default=WithdrawalStatus.PENDING
    )
    provider = models.CharField(max_length=50, default="paystack")
    provider_reference = models.CharField(
        max_length=100, null=True, blank=True, db_index=True
    )
    failure_reason = models.TextField(blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "withdrawals"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.reference} - {self.amount} {self.currency} ({self.status})"
