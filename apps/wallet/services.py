import logging
import uuid
from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.models import User, UserProfile
from apps.core.exceptions import APIException, NotFound
from apps.wallet.constants import (
    format_minor,
    validate_currency,
    validate_deposit_amount,
    validate_transfer_amount,
)
from apps.wallet.serializers import serialize_wallet

from .models import (
    Currency,
    Hold,
    HoldStatus,
    JournalEntry,
    JournalEntryType,
    LedgerAccount,
    LedgerAccountType,
    LedgerDirection,
    LedgerLine,
    Transaction,
    TransactionStatus,
    TransactionType,
    Wallet,
)
from .paystack import PaystackService

logger = logging.getLogger(__name__)


def generate_reference(prefix: str = "TXN") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:16].upper()}"


def _notify(user: User, notification_type: str, title: str, body: str, data: dict | None = None) -> None:
    try:
        from apps.notifications.services import NotificationService

        NotificationService.notify(
            user,
            notification_type=notification_type,
            title=title,
            body=body,
            data=data or {},
        )
    except Exception:  # noqa: BLE001 - notifications must not break money movement
        logger.warning("Failed to send notification to %s", user.email, exc_info=True)


class WalletService:
    # ------------------------------------------------------------------
    # Accounts and wallets
    # ------------------------------------------------------------------
    @staticmethod
    def ensure_wallet(user: User, currency: str = Currency.NGN) -> Wallet:
        currency = validate_currency(currency)
        wallet, _ = Wallet.objects.get_or_create(user=user, currency=currency)
        LedgerAccount.objects.get_or_create(
            code=f"user:{user.pk}:{currency}",
            defaults={
                "name": f"{user.email} {currency} wallet",
                "account_type": LedgerAccountType.LIABILITY,
                "currency": currency,
                "user": user,
                "wallet": wallet,
            },
        )
        return wallet

    @staticmethod
    def get_wallet(user: User, currency: str = Currency.NGN) -> Wallet:
        currency = validate_currency(currency)
        wallet = Wallet.objects.filter(user=user, currency=currency).first()
        if wallet is None:
            return WalletService.ensure_wallet(user, currency)
        return wallet

    @staticmethod
    def list_wallets(user: User) -> list[dict[str, Any]]:
        wallet = WalletService.ensure_wallet(user)
        return [serialize_wallet(wallet)]

    @staticmethod
    def serialize_wallet(wallet: Wallet) -> dict[str, Any]:
        return serialize_wallet(wallet)

    @staticmethod
    def get_wallet_by_number(wallet_number: str) -> Wallet:
        profile = (
            UserProfile.objects.select_related("user")
            .filter(wallet_number=wallet_number)
            .first()
        )
        if profile is None:
            raise NotFound("Recipient wallet number is invalid")
        return WalletService.get_wallet(profile.user)

    @staticmethod
    def get_system_account(
        code: str,
        account_type: LedgerAccountType,
        currency: str,
        name: str | None = None,
    ) -> LedgerAccount:
        account, _ = LedgerAccount.objects.get_or_create(
            code=code,
            defaults={
                "name": name or code,
                "account_type": account_type,
                "currency": currency,
                "is_system": True,
            },
        )
        return account

    # ------------------------------------------------------------------
    # Ledger
    # ------------------------------------------------------------------
    @staticmethod
    def post_entry(
        *,
        entry_type: JournalEntryType,
        lines: Iterable[dict[str, Any]],
        reference: str | None = None,
        description: str = "",
        metadata: dict[str, Any] | None = None,
        idempotency_key: str = "",
        created_by: User | None = None,
    ) -> JournalEntry:
        """Post a balanced double-entry journal entry.

        Each line is ``{"account": LedgerAccount, "direction": ..., "amount": int}``.
        """

        line_list = list(lines)
        if not line_list:
            raise APIException("A journal entry needs at least two lines", 500)

        currencies = {line["account"].currency for line in line_list}
        if len(currencies) != 1:
            raise APIException("All ledger lines must use the same currency", 500)

        debit_total = sum(
            line["amount"]
            for line in line_list
            if line["direction"] == LedgerDirection.DEBIT
        )
        credit_total = sum(
            line["amount"]
            for line in line_list
            if line["direction"] == LedgerDirection.CREDIT
        )
        if debit_total != credit_total:
            raise APIException("Ledger entry is not balanced", 500)

        with transaction.atomic():
            entry = JournalEntry.objects.create(
                reference=reference or generate_reference("JE"),
                entry_type=entry_type,
                description=description,
                metadata=metadata or {},
                idempotency_key=idempotency_key,
                created_by=created_by,
            )

            for line in line_list:
                if line["amount"] <= 0:
                    raise APIException("Ledger line amount must be positive", 500)
                LedgerLine.objects.create(
                    journal_entry=entry,
                    account=line["account"],
                    direction=line["direction"],
                    amount=line["amount"],
                    currency=line["account"].currency,
                )

            wallet_ids = {
                line["account"].wallet_id
                for line in line_list
                if line["account"].wallet_id
            }
            wallets = {
                wallet.pk: wallet
                for wallet in Wallet.objects.select_for_update()
                .filter(id__in=wallet_ids)
                .order_by("id")
            }

            for line in line_list:
                wallet_id = line["account"].wallet_id
                if not wallet_id:
                    continue
                wallet = wallets[wallet_id]
                if line["direction"] == LedgerDirection.CREDIT:
                    wallet.balance += line["amount"]
                else:
                    wallet.balance -= line["amount"]
                    if wallet.balance < 0:
                        raise APIException("Insufficient balance", 400)

            for wallet in wallets.values():
                wallet.save(update_fields=["balance", "updated_at"])

            return entry

    @staticmethod
    def ledger_balance(wallet: Wallet) -> int:
        account = wallet.ledger_account
        credits = (
            LedgerLine.objects.filter(
                account=account, direction=LedgerDirection.CREDIT
            ).aggregate(total=Sum("amount"))["total"]
            or 0
        )
        debits = (
            LedgerLine.objects.filter(
                account=account, direction=LedgerDirection.DEBIT
            ).aggregate(total=Sum("amount"))["total"]
            or 0
        )
        return credits - debits

    # ------------------------------------------------------------------
    # Holds
    # ------------------------------------------------------------------
    @staticmethod
    def create_hold(
        wallet: Wallet,
        amount: int,
        *,
        reference: str | None = None,
        reason: str = "",
        expires_at=None,
        metadata: dict[str, Any] | None = None,
    ) -> Hold:
        if amount <= 0:
            raise APIException("Hold amount must be positive", 400)

        with transaction.atomic():
            locked_wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            if locked_wallet.available_balance < amount:
                raise APIException("Insufficient available balance", 400)
            locked_wallet.held += amount
            locked_wallet.save(update_fields=["held", "updated_at"])
            return Hold.objects.create(
                wallet=locked_wallet,
                reference=reference or generate_reference("HOLD"),
                amount=amount,
                reason=reason,
                expires_at=expires_at,
                metadata=metadata or {},
            )

    @staticmethod
    def release_hold(reference: str) -> Hold:
        with transaction.atomic():
            hold = Hold.objects.select_for_update().filter(reference=reference).first()
            if hold is None:
                raise NotFound("Hold not found")
            if hold.status != HoldStatus.ACTIVE:
                return hold

            wallet = Wallet.objects.select_for_update().get(id=hold.wallet_id)
            wallet.held = max(0, wallet.held - hold.amount)
            wallet.save(update_fields=["held", "updated_at"])

            hold.status = HoldStatus.RELEASED
            hold.released_at = timezone.now()
            hold.save(update_fields=["status", "released_at", "updated_at"])
            return hold

    @staticmethod
    def capture_hold(reference: str) -> Hold:
        with transaction.atomic():
            hold = Hold.objects.select_for_update().filter(reference=reference).first()
            if hold is None:
                raise NotFound("Hold not found")
            if hold.status != HoldStatus.ACTIVE:
                return hold

            wallet = Wallet.objects.select_for_update().get(id=hold.wallet_id)
            wallet.held = max(0, wallet.held - hold.amount)
            wallet.save(update_fields=["held", "updated_at"])

            hold.status = HoldStatus.CAPTURED
            hold.captured_at = timezone.now()
            hold.save(update_fields=["status", "captured_at", "updated_at"])
            return hold

    # ------------------------------------------------------------------
    # Deposits
    # ------------------------------------------------------------------
    @staticmethod
    def initiate_deposit(
        user: User,
        amount: int,
        currency: str = Currency.NGN,
        callback_url: str | None = None,
    ) -> Transaction:
        currency = validate_currency(currency)
        amount = validate_deposit_amount(amount, currency)

        wallet = WalletService.ensure_wallet(user, currency)
        reference = generate_reference("DEP")

        txn = Transaction.objects.create(
            user=user,
            wallet=wallet,
            reference=reference,
            transaction_type=TransactionType.DEPOSIT,
            direction=LedgerDirection.CREDIT,
            amount=amount,
            currency=currency,
            status=TransactionStatus.PENDING,
            provider="paystack",
            description="Wallet deposit",
        )

        try:
            response = PaystackService().initialize_transaction(
                email=user.email,
                amount=amount,
                currency=currency,
                reference=reference,
                callback_url=callback_url or f"{settings.FRONTEND_URL}/wallet/deposit/callback",
            )
        except Exception:
            txn.status = TransactionStatus.FAILED
            txn.save(update_fields=["status", "updated_at"])
            raise

        txn.provider_reference = response.get("reference")
        txn.authorization_url = response.get("authorization_url")
        txn.access_code = response.get("access_code")
        txn.metadata = {"paystack": response}
        txn.save(
            update_fields=[
                "provider_reference",
                "authorization_url",
                "access_code",
                "metadata",
                "updated_at",
            ]
        )
        return txn

    @staticmethod
    def process_deposit(reference: str, provider_data: dict[str, Any]) -> Transaction:
        """Credit a wallet for a verified provider charge. Idempotent."""

        with transaction.atomic():
            txn = (
                Transaction.objects.select_for_update()
                .filter(reference=reference, transaction_type=TransactionType.DEPOSIT)
                .first()
            )
            if txn is None:
                raise NotFound(f"Deposit not found: {reference}")
            if txn.status == TransactionStatus.SUCCESS:
                return txn

            provider_amount = int(provider_data.get("amount", 0))
            provider_currency = str(
                provider_data.get("currency", txn.currency)
            ).upper()
            if provider_amount != txn.amount or provider_currency != txn.currency:
                txn.status = TransactionStatus.FAILED
                txn.metadata = {
                    **(txn.metadata or {}),
                    "provider_data": provider_data,
                    "failure": "amount_or_currency_mismatch",
                }
                txn.save(update_fields=["status", "metadata", "updated_at"])
                raise APIException("Deposit amount or currency does not match", 400)

            wallet = Wallet.objects.select_for_update().get(id=txn.wallet_id)
            clearing = WalletService.get_system_account(
                f"system:paystack_clearing:{txn.currency}",
                LedgerAccountType.ASSET,
                txn.currency,
                "Paystack clearing",
            )
            user_account = wallet.ledger_account

            entry = WalletService.post_entry(
                entry_type=JournalEntryType.DEPOSIT,
                lines=[
                    {
                        "account": clearing,
                        "direction": LedgerDirection.DEBIT,
                        "amount": txn.amount,
                    },
                    {
                        "account": user_account,
                        "direction": LedgerDirection.CREDIT,
                        "amount": txn.amount,
                    },
                ],
                reference=generate_reference("JE"),
                description=f"Deposit {txn.reference}",
                metadata={"transaction_reference": txn.reference},
                created_by=txn.user,
            )

            wallet.refresh_from_db()
            txn.status = TransactionStatus.SUCCESS
            txn.journal_entry = entry
            txn.balance_after = wallet.balance
            txn.metadata = {
                **(txn.metadata or {}),
                "provider_data": provider_data,
            }
            txn.save(
                update_fields=[
                    "status",
                    "journal_entry",
                    "balance_after",
                    "metadata",
                    "updated_at",
                ]
            )

            transaction.on_commit(
                lambda: _notify(
                    txn.user,
                    "deposit",
                    "Deposit received",
                    f"{format_minor(txn.amount, txn.currency)} has been added to your wallet.",
                    {"reference": txn.reference},
                )
            )
            return txn

    # ------------------------------------------------------------------
    # Transfers
    # ------------------------------------------------------------------
    @staticmethod
    def transfer(
        sender: User,
        recipient_wallet_number: str,
        amount: int,
        currency: str = settings.DEFAULT_CURRENCY,
        *,
        note: str = "",
        pin: str | None = None,
    ) -> Transaction:
        currency = validate_currency(currency)
        amount = validate_transfer_amount(amount, currency)

        from apps.accounts.services import require_transaction_pin

        require_transaction_pin(sender, pin)

        recipient_profile = (
            UserProfile.objects.select_related("user")
            .filter(wallet_number=recipient_wallet_number)
            .first()
        )
        if recipient_profile is None:
            raise NotFound("Recipient wallet number is invalid")
        recipient = recipient_profile.user
        if recipient.pk == sender.pk:
            raise APIException("You cannot transfer to yourself", 400)

        sender_wallet = WalletService.get_wallet(sender, currency)
        recipient_wallet = WalletService.ensure_wallet(recipient, currency)

        with transaction.atomic():
            wallets = {
                wallet.pk: wallet
                for wallet in Wallet.objects.select_for_update()
                .filter(pk__in=[sender_wallet.pk, recipient_wallet.pk])
                .order_by("id")
            }
            sender_wallet = wallets[sender_wallet.pk]
            recipient_wallet = wallets[recipient_wallet.pk]

            if sender_wallet.available_balance < amount:
                raise APIException("Insufficient balance", 400)

            entry = WalletService.post_entry(
                entry_type=JournalEntryType.TRANSFER,
                lines=[
                    {
                        "account": sender_wallet.ledger_account,
                        "direction": LedgerDirection.DEBIT,
                        "amount": amount,
                    },
                    {
                        "account": recipient_wallet.ledger_account,
                        "direction": LedgerDirection.CREDIT,
                        "amount": amount,
                    },
                ],
                reference=generate_reference("JE"),
                description=f"Transfer {sender.email} -> {recipient.email}",
                metadata={"note": note},
                created_by=sender,
            )

            sender_wallet.refresh_from_db()
            recipient_wallet.refresh_from_db()
            base_reference = generate_reference("TRF")

            out_txn = Transaction.objects.create(
                user=sender,
                wallet=sender_wallet,
                journal_entry=entry,
                reference=base_reference,
                transaction_type=TransactionType.TRANSFER_OUT,
                direction=LedgerDirection.DEBIT,
                amount=amount,
                currency=currency,
                status=TransactionStatus.SUCCESS,
                balance_after=sender_wallet.balance,
                counterparty_user=recipient,
                counterparty_wallet_number=recipient_profile.wallet_number,
                description=note or "Wallet transfer",
                metadata={"journal_reference": entry.reference},
            )

            Transaction.objects.create(
                user=recipient,
                wallet=recipient_wallet,
                journal_entry=entry,
                reference=f"{base_reference}-IN",
                transaction_type=TransactionType.TRANSFER_IN,
                direction=LedgerDirection.CREDIT,
                amount=amount,
                currency=currency,
                status=TransactionStatus.SUCCESS,
                balance_after=recipient_wallet.balance,
                counterparty_user=sender,
                counterparty_wallet_number=sender.wallet_number,
                description=note or "Wallet transfer",
                metadata={"journal_reference": entry.reference},
            )

            transaction.on_commit(
                lambda: (
                    _notify(
                        sender,
                        "transfer_out",
                        "Transfer sent",
                        f"You sent {format_minor(amount, currency)} to {recipient.email}.",
                        {"reference": out_txn.reference},
                    ),
                    _notify(
                        recipient,
                        "transfer_in",
                        "Money received",
                        f"You received {format_minor(amount, currency)} from {sender.email}.",
                        {"reference": f"{base_reference}-IN"},
                    ),
                )
            )
            return out_txn

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    @staticmethod
    def get_transactions(user: User):
        return Transaction.objects.filter(user=user).order_by("-created_at")

    @staticmethod
    def get_transaction(user: User, reference: str) -> Transaction:
        txn = Transaction.objects.filter(user=user, reference=reference).first()
        if txn is None:
            raise NotFound("Transaction not found")
        return txn

    @staticmethod
    def reconcile_wallet(wallet: Wallet) -> dict[str, Any]:
        ledger_balance = WalletService.ledger_balance(wallet)
        return {
            "wallet_id": wallet.pk,
            "currency": wallet.currency,
            "cached_balance": wallet.balance,
            "ledger_balance": ledger_balance,
            "difference": wallet.balance - ledger_balance,
            "matches": wallet.balance == ledger_balance,
        }
