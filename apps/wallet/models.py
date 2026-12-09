from __future__ import annotations

import uuid

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import BaseModel


class Currency(models.TextChoices):
    NGN = "NGN", "Nigerian Naira"


class Wallet(BaseModel):
    """A user's balance for one currency.

    ``balance`` is the ledger balance. ``held`` is money reserved for pending
    payments or subscriptions. Available money is ``balance - held``.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallets"
    )
    user_id: int
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.NGN
    )
    balance = models.BigIntegerField(
        default=0, validators=[MinValueValidator(0)]
    )
    held = models.BigIntegerField(default=0, validators=[MinValueValidator(0)])
    updated_at = models.DateTimeField(auto_now=True)

    # Reverse OneToOne relation from LedgerAccount.
    ledger_account: LedgerAccount

    class Meta:
        db_table = "wallets"
        verbose_name = "Wallet"
        verbose_name_plural = "Wallets"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "currency"], name="unique_wallet_per_user_currency"
            ),
            models.CheckConstraint(
                condition=models.Q(balance__gte=0), name="wallet_balance_non_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(held__gte=0), name="wallet_held_non_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(held__lte=models.F("balance")),
                name="wallet_held_not_above_balance",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user.email} - {self.currency} {self.balance}"

    @property
    def available_balance(self) -> int:
        return max(0, self.balance - self.held)

    def credit(self, amount: int) -> None:
        if amount <= 0:
            raise ValueError("Credit amount must be positive")
        self.balance += amount
        self.save(update_fields=["balance", "updated_at"])

    def debit(self, amount: int) -> None:
        if amount <= 0:
            raise ValueError("Debit amount must be positive")
        if self.available_balance < amount:
            raise ValueError("Insufficient balance")
        self.balance -= amount
        self.save(update_fields=["balance", "updated_at"])


class LedgerAccountType(models.TextChoices):
    ASSET = "asset", "Asset"
    LIABILITY = "liability", "Liability"
    EQUITY = "equity", "Equity"
    REVENUE = "revenue", "Revenue"
    EXPENSE = "expense", "Expense"


class LedgerAccount(BaseModel):
    """A double-entry account.

    User wallets are liability accounts with a ``wallet`` link. Platform
    accounts (clearing, revenue, payables) have ``is_system=True``.
    """

    code = models.CharField(max_length=100, unique=True, db_index=True)
    name = models.CharField(max_length=150)
    account_type = models.CharField(max_length=20, choices=LedgerAccountType.choices)
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.NGN
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="ledger_accounts",
    )
    wallet = models.OneToOneField(
        Wallet,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="ledger_account",
    )
    is_system = models.BooleanField(default=False)

    class Meta:
        db_table = "ledger_accounts"
        ordering = ["code"]

    def __str__(self) -> str:
        return f"{self.code} ({self.currency})"


class JournalEntryType(models.TextChoices):
    DEPOSIT = "deposit", "Deposit"
    TRANSFER = "transfer", "Transfer"
    WITHDRAWAL = "withdrawal", "Withdrawal"
    PAYMENT = "payment", "Payment"
    REFUND = "refund", "Refund"
    SUBSCRIPTION = "subscription", "Subscription"
    FEE = "fee", "Fee"
    REVERSAL = "reversal", "Reversal"
    ADJUSTMENT = "adjustment", "Adjustment"


class JournalEntryStatus(models.TextChoices):
    POSTED = "posted", "Posted"
    REVERSED = "reversed", "Reversed"


class JournalEntry(BaseModel):
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    entry_type = models.CharField(max_length=20, choices=JournalEntryType.choices)
    status = models.CharField(
        max_length=20, choices=JournalEntryStatus.choices, default=JournalEntryStatus.POSTED
    )
    description = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    idempotency_key = models.CharField(max_length=128, blank=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="journal_entries",
    )

    # Reverse ForeignKey relation from LedgerLine.
    lines: models.Manager[LedgerLine]

    class Meta:
        db_table = "journal_entries"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.entry_type} {self.reference}"


class LedgerDirection(models.TextChoices):
    DEBIT = "debit", "Debit"
    CREDIT = "credit", "Credit"


class LedgerLine(BaseModel):
    journal_entry = models.ForeignKey(
        JournalEntry, on_delete=models.CASCADE, related_name="lines"
    )
    account = models.ForeignKey(
        LedgerAccount, on_delete=models.PROTECT, related_name="lines"
    )
    direction = models.CharField(max_length=10, choices=LedgerDirection.choices)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(
        max_length=3, choices=Currency.choices, default=Currency.NGN
    )

    class Meta:
        db_table = "ledger_lines"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="ledger_line_amount_positive"
            )
        ]
        indexes = [models.Index(fields=["account", "direction"])]

    def __str__(self) -> str:
        return f"{self.direction} {self.amount} {self.currency} -> {self.account.code}"


class HoldStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    RELEASED = "released", "Released"
    CAPTURED = "captured", "Captured"
    EXPIRED = "expired", "Expired"


class Hold(BaseModel):
    wallet = models.ForeignKey(Wallet, on_delete=models.CASCADE, related_name="holds")
    wallet_id: uuid.UUID
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    amount = models.PositiveBigIntegerField()
    status = models.CharField(
        max_length=20, choices=HoldStatus.choices, default=HoldStatus.ACTIVE
    )
    reason = models.CharField(max_length=255, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    released_at = models.DateTimeField(null=True, blank=True)
    captured_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "holds"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="hold_amount_positive"
            )
        ]

    def __str__(self) -> str:
        return f"{self.reference} {self.amount} ({self.status})"


class TransactionType(models.TextChoices):
    DEPOSIT = "deposit", "Deposit"
    WITHDRAWAL = "withdrawal", "Withdrawal"
    TRANSFER_IN = "transfer_in", "Transfer in"
    TRANSFER_OUT = "transfer_out", "Transfer out"
    PAYMENT = "payment", "Payment"
    REFUND = "refund", "Refund"
    SUBSCRIPTION = "subscription", "Subscription"
    FEE = "fee", "Fee"
    REVERSAL = "reversal", "Reversal"


class TransactionStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    SUCCESS = "success", "Success"
    FAILED = "failed", "Failed"
    REVERSED = "reversed", "Reversed"


class Transaction(BaseModel):
    """User-facing transaction feed.

    Accounting truth lives in the ledger. This table is optimized for history
    screens and provider references.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transactions"
    )
    user_id: int
    wallet = models.ForeignKey(
        Wallet, on_delete=models.CASCADE, related_name="transactions"
    )
    wallet_id: uuid.UUID
    journal_entry = models.ForeignKey(
        JournalEntry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transactions",
    )
    reference = models.CharField(max_length=100, unique=True, db_index=True)
    transaction_type = models.CharField(max_length=20, choices=TransactionType.choices)
    direction = models.CharField(max_length=10, choices=LedgerDirection.choices)
    amount = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3, choices=Currency.choices)
    status = models.CharField(
        max_length=20,
        choices=TransactionStatus.choices,
        default=TransactionStatus.PENDING,
    )
    balance_after = models.BigIntegerField(null=True, blank=True)
    counterparty_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="counterparty_transactions",
    )
    counterparty_wallet_number = models.CharField(max_length=13, null=True, blank=True)
    provider = models.CharField(max_length=50, blank=True)
    provider_reference = models.CharField(
        max_length=100, null=True, blank=True, db_index=True
    )
    authorization_url = models.URLField(null=True, blank=True)
    access_code = models.CharField(max_length=100, null=True, blank=True)
    description = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "transactions"
        verbose_name = "Transaction"
        verbose_name_plural = "Transactions"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "currency", "created_at"]),
            models.Index(fields=["user", "status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.transaction_type} {self.amount} {self.currency} - {self.status}"


class WebhookEvent(BaseModel):
    provider = models.CharField(max_length=50, db_index=True)
    event_id = models.CharField(max_length=150, db_index=True)
    event_type = models.CharField(max_length=100, blank=True)
    payload = models.JSONField(default=dict)
    signature_valid = models.BooleanField(default=False)
    processed_at = models.DateTimeField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "webhook_events"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "event_id"], name="unique_webhook_event"
            )
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.provider}:{self.event_type}:{self.event_id}"
