import logging
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.services import require_transaction_pin
from apps.core.exceptions import APIException, Conflict, NotFound
from apps.wallet.constants import validate_currency, validate_withdrawal_amount
from apps.wallet.models import (
    Currency,
    JournalEntryType,
    LedgerAccountType,
    LedgerDirection,
    Transaction,
    TransactionStatus,
    TransactionType,
    Wallet,
)
from apps.wallet.paystack import PaystackService
from apps.wallet.services import WalletService, generate_reference

from .models import BankAccount, Withdrawal, WithdrawalStatus

logger = logging.getLogger(__name__)


TEST_BANKS = [
    {"name": "Test Bank", "code": "000", "currency": "NGN"},
    {"name": "Demo Microfinance Bank", "code": "001", "currency": "NGN"},
]


class PayoutService:
    @staticmethod
    def list_banks(currency: str = Currency.NGN) -> list[dict[str, Any]]:
        if settings.PAYOUTS_TEST_MODE:
            return TEST_BANKS
        return PaystackService().list_banks(currency)

    @staticmethod
    def resolve_account(account_number: str, bank_code: str) -> dict[str, Any]:
        if settings.PAYOUTS_TEST_MODE:
            return {
                "account_name": "TEST ACCOUNT",
                "account_number": account_number,
                "bank_code": bank_code,
            }
        return PaystackService().resolve_account(account_number, bank_code)

    @staticmethod
    def add_bank_account(
        user,
        *,
        bank_code: str,
        account_number: str,
        currency: str = Currency.NGN,
        bank_name: str = "",
    ) -> BankAccount:
        currency = validate_currency(currency)

        if BankAccount.objects.filter(
            user=user,
            bank_code=bank_code,
            account_number=account_number,
            currency=currency,
        ).exists():
            raise Conflict("This bank account has already been added")

        resolved = PayoutService.resolve_account(account_number, bank_code)
        account_name = resolved.get("account_name") or ""
        if not account_name:
            raise APIException("Could not resolve this bank account", 400)

        recipient_code = ""
        if not settings.PAYOUTS_TEST_MODE:
            recipient = PaystackService().create_transfer_recipient(
                name=account_name,
                account_number=account_number,
                bank_code=bank_code,
                currency=currency,
            )
            recipient_code = recipient.get("recipient_code", "")

        with transaction.atomic():
            account = BankAccount.objects.create(
                user=user,
                bank_code=bank_code,
                account_number=account_number,
                currency=currency,
                bank_name=bank_name or resolved.get("bank_name", bank_code),
                account_name=account_name,
                recipient_code=recipient_code,
                is_verified=True,
                is_default=not BankAccount.objects.filter(user=user).exists(),
            )
            return account

    @staticmethod
    def list_bank_accounts(user) -> list[BankAccount]:
        return list(BankAccount.objects.filter(user=user))

    @staticmethod
    def delete_bank_account(user, account_id: UUID) -> None:
        account = BankAccount.objects.filter(user=user, id=account_id).first()
        if account is None:
            raise NotFound("Bank account not found")
        if Withdrawal.objects.filter(bank_account=account).exists():
            raise APIException(
                "This account has withdrawal history and cannot be removed", 400
            )
        account.delete()

    @staticmethod
    def initiate_withdrawal(
        user,
        *,
        bank_account_id: UUID,
        amount: int,
        currency: str = Currency.NGN,
        pin: str | None = None,
    ) -> Withdrawal:
        if not settings.PAYOUTS_ENABLED and not settings.PAYOUTS_TEST_MODE:
            raise APIException("Withdrawals are not enabled yet", 503)

        currency = validate_currency(currency)
        amount = validate_withdrawal_amount(amount, currency)
        require_transaction_pin(user, pin)

        bank_account = BankAccount.objects.filter(user=user, id=bank_account_id).first()
        if bank_account is None:
            raise NotFound("Bank account not found")

        wallet = WalletService.get_wallet(user, currency)
        reference = generate_reference("WDR")

        with transaction.atomic():
            wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            if wallet.available_balance < amount:
                raise APIException("Insufficient balance", 400)

            withdrawal = Withdrawal.objects.create(
                user=user,
                wallet=wallet,
                bank_account=bank_account,
                reference=reference,
                amount=amount,
                currency=currency,
                status=WithdrawalStatus.PENDING,
            )

            payout_clearing = WalletService.get_system_account(
                f"system:payout_clearing:{currency}",
                LedgerAccountType.ASSET,
                currency,
                "Payout clearing",
            )
            entry = WalletService.post_entry(
                entry_type=JournalEntryType.WITHDRAWAL,
                lines=[
                    {
                        "account": wallet.ledger_account,
                        "direction": LedgerDirection.DEBIT,
                        "amount": amount,
                    },
                    {
                        "account": payout_clearing,
                        "direction": LedgerDirection.CREDIT,
                        "amount": amount,
                    },
                ],
                reference=generate_reference("JE"),
                description=f"Withdrawal {reference}",
                metadata={"withdrawal_reference": reference},
                created_by=user,
            )

            Transaction.objects.create(
                user=user,
                wallet=wallet,
                journal_entry=entry,
                reference=reference,
                transaction_type=TransactionType.WITHDRAWAL,
                direction=LedgerDirection.DEBIT,
                amount=amount,
                currency=currency,
                status=TransactionStatus.PENDING,
                description="Bank withdrawal",
            )

        if settings.PAYOUTS_TEST_MODE:
            withdrawal.status = WithdrawalStatus.PAID
            withdrawal.provider = "test"
            withdrawal.provider_reference = reference
            withdrawal.processed_at = timezone.now()
            withdrawal.metadata = {"test_mode": True}
            withdrawal.save(
                update_fields=[
                    "status",
                    "provider",
                    "provider_reference",
                    "processed_at",
                    "metadata",
                    "updated_at",
                ]
            )
            Transaction.objects.filter(reference=reference).update(
                status=TransactionStatus.SUCCESS
            )
            return withdrawal

        try:
            provider = PaystackService().initiate_transfer(
                amount=amount,
                recipient_code=bank_account.recipient_code,
                reference=reference,
                currency=currency,
            )
        except Exception as exc:
            PayoutService._reverse_failed_withdrawal(withdrawal, "Provider rejected the transfer")
            raise APIException("Provider rejected the transfer", 502) from exc

        withdrawal.status = WithdrawalStatus.PROCESSING
        withdrawal.provider_reference = provider.get("reference") or reference
        withdrawal.metadata = {"provider": provider}
        withdrawal.save(
            update_fields=["status", "provider_reference", "metadata", "updated_at"]
        )
        Transaction.objects.filter(reference=reference).update(status=TransactionStatus.PENDING)
        return withdrawal

    @staticmethod
    def _reverse_failed_withdrawal(withdrawal: Withdrawal, reason: str) -> None:
        with transaction.atomic():
            withdrawal = Withdrawal.objects.select_for_update().get(pk=withdrawal.pk)
            if withdrawal.status in {WithdrawalStatus.FAILED, WithdrawalStatus.REVERSED}:
                return

            wallet = Wallet.objects.select_for_update().get(id=withdrawal.wallet_id)
            payout_clearing = WalletService.get_system_account(
                f"system:payout_clearing:{withdrawal.currency}",
                LedgerAccountType.ASSET,
                withdrawal.currency,
                "Payout clearing",
            )
            WalletService.post_entry(
                entry_type=JournalEntryType.REVERSAL,
                lines=[
                    {
                        "account": payout_clearing,
                        "direction": LedgerDirection.DEBIT,
                        "amount": withdrawal.amount,
                    },
                    {
                        "account": wallet.ledger_account,
                        "direction": LedgerDirection.CREDIT,
                        "amount": withdrawal.amount,
                    },
                ],
                reference=generate_reference("JE"),
                description=f"Reversal for failed withdrawal {withdrawal.reference}",
                metadata={"withdrawal_reference": withdrawal.reference},
                created_by=withdrawal.user,
            )

            withdrawal.status = WithdrawalStatus.FAILED
            withdrawal.failure_reason = reason
            withdrawal.save(
                update_fields=["status", "failure_reason", "updated_at"]
            )
            Transaction.objects.filter(reference=withdrawal.reference).update(
                status=TransactionStatus.FAILED
            )

    @staticmethod
    def process_transfer_webhook(event_type: str, data: dict[str, Any]) -> None:
        provider_reference = data.get("reference")
        if not provider_reference:
            return
        withdrawal = Withdrawal.objects.filter(
            provider_reference=provider_reference
        ).first() or Withdrawal.objects.filter(reference=provider_reference).first()
        if withdrawal is None:
            logger.warning("Withdrawal not found for webhook: %s", provider_reference)
            return

        if event_type == "transfer.success":
            withdrawal.status = WithdrawalStatus.PAID
            withdrawal.processed_at = timezone.now()
            withdrawal.save(update_fields=["status", "processed_at", "updated_at"])
            Transaction.objects.filter(reference=withdrawal.reference).update(
                status=TransactionStatus.SUCCESS
            )
        else:
            reason = data.get("reason") or event_type
            PayoutService._reverse_failed_withdrawal(withdrawal, reason)

    @staticmethod
    def list_withdrawals(user):
        return Withdrawal.objects.filter(user=user).order_by("-created_at")

    @staticmethod
    def get_withdrawal(user, reference: str) -> Withdrawal:
        withdrawal = Withdrawal.objects.filter(user=user, reference=reference).first()
        if withdrawal is None:
            raise NotFound("Withdrawal not found")
        return withdrawal
