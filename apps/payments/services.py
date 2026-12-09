import logging
import secrets
from datetime import datetime
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.services import require_transaction_pin
from apps.core.exceptions import APIException, Conflict, Forbidden, NotFound
from apps.wallet.constants import format_minor, validate_currency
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
from apps.wallet.services import WalletService, generate_reference

from .models import (
    Biller,
    BillerStatus,
    BillPayment,
    BillPaymentStatus,
    Merchant,
    MerchantStatus,
    PaymentIntent,
    PaymentIntentStatus,
    PaymentLink,
    PaymentLinkStatus,
    Refund,
    RefundStatus,
)

logger = logging.getLogger(__name__)


def _notify(user, notification_type: str, title: str, body: str, data: dict | None = None) -> None:
    try:
        from apps.notifications.services import NotificationService

        NotificationService.notify(
            user,
            notification_type=notification_type,
            title=title,
            body=body,
            data=data or {},
        )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to send payment notification", exc_info=True)


def _unique_slug(value: str, model) -> str:
    base = slugify(value)[:60] or "merchant"
    candidate = base
    while model.objects.filter(slug=candidate).exists():
        candidate = f"{base}-{secrets.token_hex(2)}"
    return candidate


class MerchantService:
    @staticmethod
    def create_merchant(
        user,
        *,
        business_name: str,
        email: str = "",
        phone: str = "",
        fee_percent: Decimal | str = "0.00",
    ) -> Merchant:
        if Merchant.objects.filter(user=user).exists():
            raise Conflict("You already have a merchant account")

        wallet = WalletService.ensure_wallet(user, Currency.NGN)
        merchant = Merchant.objects.create(
            user=user,
            business_name=business_name.strip(),
            slug=_unique_slug(business_name, Merchant),
            email=email or user.email,
            phone=phone or user.phone,
            settlement_wallet=wallet,
            fee_percent=Decimal(str(fee_percent)),
            status=MerchantStatus.ACTIVE,
        )
        return merchant

    @staticmethod
    def get_merchant(user) -> Merchant:
        merchant = Merchant.objects.filter(user=user).first()
        if merchant is None:
            raise NotFound("Merchant account not found")
        return merchant

    @staticmethod
    def update_merchant(user, **fields) -> Merchant:
        merchant = MerchantService.get_merchant(user)
        allowed = {"business_name", "email", "phone", "logo_url"}
        for key, value in fields.items():
            if key in allowed and value is not None:
                setattr(merchant, key, value)
        merchant.save()
        return merchant

    @staticmethod
    def create_payment_link(
        merchant: Merchant,
        *,
        amount: int,
        currency: str = Currency.NGN,
        description: str = "",
        single_use: bool = True,
        expires_at: datetime | None = None,
    ) -> PaymentLink:
        currency = validate_currency(currency)
        if amount <= 0:
            raise APIException("Amount must be greater than zero", 400)
        return PaymentLink.objects.create(
            merchant=merchant,
            reference=generate_reference("PAY"),
            amount=amount,
            currency=currency,
            description=description,
            single_use=single_use,
            expires_at=expires_at,
        )

    @staticmethod
    def get_public_link(reference: str) -> PaymentLink:
        link = PaymentLink.objects.select_related("merchant").filter(reference=reference).first()
        if link is None:
            raise NotFound("Payment link not found")
        if link.expires_at and link.expires_at <= timezone.now():
            if link.status == PaymentLinkStatus.ACTIVE:
                link.status = PaymentLinkStatus.EXPIRED
                link.save(update_fields=["status", "updated_at"])
            raise APIException("This payment link has expired", 400)
        if link.status != PaymentLinkStatus.ACTIVE:
            raise APIException("This payment link is no longer active", 400)
        return link

    @staticmethod
    def list_links(merchant: Merchant):
        return PaymentLink.objects.filter(merchant=merchant).order_by("-created_at")


class PaymentService:
    @staticmethod
    def create_intent(
        user,
        *,
        payment_link_reference: str | None = None,
        merchant_slug: str | None = None,
        amount: int | None = None,
        currency: str = Currency.NGN,
        description: str = "",
        idempotency_key: str = "",
    ) -> PaymentIntent:
        if payment_link_reference:
            link = MerchantService.get_public_link(payment_link_reference)
            merchant = link.merchant
            amount = link.amount
            currency = link.currency
            description = description or link.description
        elif merchant_slug:
            merchant = Merchant.objects.filter(slug=merchant_slug).first()
            if merchant is None:
                raise NotFound("Merchant not found")
            if merchant.status != MerchantStatus.ACTIVE:
                raise APIException("This merchant cannot accept payments", 400)
            if not amount or amount <= 0:
                raise APIException("Amount is required", 400)
            currency = validate_currency(currency)
            link = None
        else:
            raise APIException("Provide a payment link or merchant", 400)

        return PaymentIntent.objects.create(
            payer=user,
            merchant=merchant,
            payment_link=link,
            reference=generate_reference("PI"),
            amount=amount,
            currency=currency,
            description=description,
            idempotency_key=idempotency_key,
            status=PaymentIntentStatus.CREATED,
        )

    @staticmethod
    def confirm_intent(user, reference: str, pin: str | None = None) -> PaymentIntent:
        with transaction.atomic():
            intent = (
                PaymentIntent.objects.select_for_update()
                .select_related("merchant", "payment_link")
                .filter(reference=reference)
                .first()
            )
            if intent is None or intent.payer_id != user.pk:
                raise NotFound("Payment not found")
            if intent.status == PaymentIntentStatus.SUCCEEDED:
                return intent
            if intent.status not in {
                PaymentIntentStatus.CREATED,
                PaymentIntentStatus.REQUIRES_CONFIRMATION,
            }:
                raise APIException("This payment cannot be confirmed", 400)
            if intent.expires_at and intent.expires_at <= timezone.now():
                intent.status = PaymentIntentStatus.FAILED
                intent.save(update_fields=["status"])
                raise APIException("This payment has expired", 400)

            if intent.payment_link is not None:
                link = intent.payment_link
                if link.expires_at and link.expires_at <= timezone.now():
                    link.status = PaymentLinkStatus.EXPIRED
                    link.save(update_fields=["status", "updated_at"])
                    raise APIException("This payment link has expired", 400)
                if link.status != PaymentLinkStatus.ACTIVE:
                    raise APIException("This payment link is no longer active", 400)

            require_transaction_pin(user, pin)

            wallet = WalletService.get_wallet(user, intent.currency)
            wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            if wallet.available_balance < intent.amount:
                raise APIException("Insufficient balance", 400)

            fee = int(Decimal(intent.amount) * intent.merchant.fee_percent / 100)
            merchant_amount = intent.amount - fee

            merchant_account = WalletService.get_system_account(
                f"merchant:{intent.merchant_id}:payable:{intent.currency}",
                LedgerAccountType.LIABILITY,
                intent.currency,
                f"{intent.merchant.business_name} payable",
            )
            lines = [
                {
                    "account": wallet.ledger_account,
                    "direction": LedgerDirection.DEBIT,
                    "amount": intent.amount,
                },
            ]
            if merchant_amount:
                lines.append(
                    {
                        "account": merchant_account,
                        "direction": LedgerDirection.CREDIT,
                        "amount": merchant_amount,
                    }
                )
            if fee:
                revenue_account = WalletService.get_system_account(
                    f"system:revenue:{intent.currency}",
                    LedgerAccountType.REVENUE,
                    intent.currency,
                    "Platform revenue",
                )
                lines.append(
                    {
                        "account": revenue_account,
                        "direction": LedgerDirection.CREDIT,
                        "amount": fee,
                    }
                )

            entry = WalletService.post_entry(
                entry_type=JournalEntryType.PAYMENT,
                lines=lines,
                reference=generate_reference("JE"),
                description=f"Payment to {intent.merchant.business_name}",
                metadata={"payment_reference": intent.reference},
                created_by=user,
            )

            wallet.refresh_from_db()
            intent.status = PaymentIntentStatus.SUCCEEDED
            intent.fee = fee
            intent.paid_at = timezone.now()
            intent.save(update_fields=["status", "fee", "paid_at"])

            Transaction.objects.create(
                user=user,
                wallet=wallet,
                journal_entry=entry,
                reference=intent.reference,
                transaction_type=TransactionType.PAYMENT,
                direction=LedgerDirection.DEBIT,
                amount=intent.amount,
                currency=intent.currency,
                status=TransactionStatus.SUCCESS,
                balance_after=wallet.balance,
                description=f"Payment to {intent.merchant.business_name}",
                metadata={"merchant_id": str(intent.merchant_id)},
            )

            if intent.payment_link and intent.payment_link.single_use:
                intent.payment_link.status = PaymentLinkStatus.PAID
                intent.payment_link.save(update_fields=["status", "updated_at"])

            transaction.on_commit(
                lambda: _notify(
                    user,
                    "payment",
                    "Payment successful",
                    f"You paid {format_minor(intent.amount, intent.currency)} to {intent.merchant.business_name}.",
                    {"reference": intent.reference},
                )
            )
            return intent

    @staticmethod
    def refund_intent(
        user,
        reference: str,
        *,
        amount: int | None = None,
        reason: str = "",
    ) -> Refund:
        with transaction.atomic():
            intent = (
                PaymentIntent.objects.select_for_update()
                .select_related("merchant")
                .filter(reference=reference)
                .first()
            )
            if intent is None:
                raise NotFound("Payment not found")
            if user.pk not in {intent.payer_id, intent.merchant.user_id}:
                raise Forbidden("You cannot refund this payment")
            if intent.status not in {
                PaymentIntentStatus.SUCCEEDED,
                PaymentIntentStatus.REFUNDED,
            }:
                raise APIException("Only successful payments can be refunded", 400)

            refunded = sum(
                refund.amount
                for refund in Refund.objects.filter(
                    payment_intent=intent, status=RefundStatus.SUCCEEDED
                )
            )
            refundable = intent.amount - refunded
            refund_amount = amount or refundable
            if refund_amount <= 0 or refund_amount > refundable:
                raise APIException("Invalid refund amount", 400)

            fee_portion = int(Decimal(intent.fee) * Decimal(refund_amount) / Decimal(intent.amount))
            merchant_portion = refund_amount - fee_portion

            wallet = WalletService.get_wallet(intent.payer, intent.currency)
            wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            merchant_account = WalletService.get_system_account(
                f"merchant:{intent.merchant_id}:payable:{intent.currency}",
                LedgerAccountType.LIABILITY,
                intent.currency,
                f"{intent.merchant.business_name} payable",
            )

            lines = [
                {
                    "account": wallet.ledger_account,
                    "direction": LedgerDirection.CREDIT,
                    "amount": refund_amount,
                },
            ]
            if merchant_portion:
                lines.append(
                    {
                        "account": merchant_account,
                        "direction": LedgerDirection.DEBIT,
                        "amount": merchant_portion,
                    }
                )
            if fee_portion:
                revenue_account = WalletService.get_system_account(
                    f"system:revenue:{intent.currency}",
                    LedgerAccountType.REVENUE,
                    intent.currency,
                    "Platform revenue",
                )
                lines.append(
                    {
                        "account": revenue_account,
                        "direction": LedgerDirection.DEBIT,
                        "amount": fee_portion,
                    }
                )

            entry = WalletService.post_entry(
                entry_type=JournalEntryType.REFUND,
                lines=lines,
                reference=generate_reference("JE"),
                description=f"Refund for {intent.reference}",
                metadata={"payment_reference": intent.reference},
                created_by=user,
            )

            refund = Refund.objects.create(
                payment_intent=intent,
                reference=generate_reference("RFD"),
                amount=refund_amount,
                currency=intent.currency,
                status=RefundStatus.SUCCEEDED,
                reason=reason,
            )

            wallet.refresh_from_db()
            Transaction.objects.create(
                user=intent.payer,
                wallet=wallet,
                journal_entry=entry,
                reference=refund.reference,
                transaction_type=TransactionType.REFUND,
                direction=LedgerDirection.CREDIT,
                amount=refund_amount,
                currency=intent.currency,
                status=TransactionStatus.SUCCESS,
                balance_after=wallet.balance,
                description=f"Refund from {intent.merchant.business_name}",
                metadata={"payment_reference": intent.reference},
            )

            if refunded + refund_amount >= intent.amount:
                intent.status = PaymentIntentStatus.REFUNDED
                intent.save(update_fields=["status"])

            return refund

    @staticmethod
    def process_refund_webhook(event_type: str, data: dict[str, Any]) -> None:
        reference = data.get("reference")
        if not reference:
            return
        refund = (
            Refund.objects.filter(provider_reference=reference).first()
            or Refund.objects.filter(reference=reference).first()
        )
        if refund is None:
            logger.warning("Refund not found for webhook: %s", reference)
            return
        refund.status = (
            RefundStatus.SUCCEEDED if event_type == "refund.processed" else RefundStatus.FAILED
        )
        refund.save(update_fields=["status", "updated_at"])

    @staticmethod
    def list_intents(user):
        return PaymentIntent.objects.filter(payer=user).order_by("-created_at")

    @staticmethod
    def get_intent(user, reference: str) -> PaymentIntent:
        intent = PaymentIntent.objects.filter(payer=user, reference=reference).first()
        if intent is None:
            raise NotFound("Payment not found")
        return intent


class BillService:
    @staticmethod
    def list_billers() -> list[Biller]:
        return list(Biller.objects.filter(status=BillerStatus.ACTIVE))

    @staticmethod
    def pay_bill(
        user,
        *,
        biller_slug: str,
        amount: int,
        currency: str = Currency.NGN,
        pin: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> BillPayment:
        currency = validate_currency(currency)
        if amount <= 0:
            raise APIException("Amount must be greater than zero", 400)
        require_transaction_pin(user, pin)

        biller = Biller.objects.filter(slug=biller_slug, status=BillerStatus.ACTIVE).first()
        if biller is None:
            raise NotFound("Biller not found")

        with transaction.atomic():
            wallet = WalletService.get_wallet(user, currency)
            wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
            if wallet.available_balance < amount:
                raise APIException("Insufficient balance", 400)

            clearing = WalletService.get_system_account(
                f"system:biller_clearing:{currency}",
                LedgerAccountType.ASSET,
                currency,
                "Biller clearing",
            )
            entry = WalletService.post_entry(
                entry_type=JournalEntryType.PAYMENT,
                lines=[
                    {
                        "account": wallet.ledger_account,
                        "direction": LedgerDirection.DEBIT,
                        "amount": amount,
                    },
                    {
                        "account": clearing,
                        "direction": LedgerDirection.CREDIT,
                        "amount": amount,
                    },
                ],
                reference=generate_reference("JE"),
                description=f"Bill payment: {biller.name}",
                metadata=metadata or {},
                created_by=user,
            )

            payment = BillPayment.objects.create(
                user=user,
                biller=biller,
                reference=generate_reference("BILL"),
                amount=amount,
                currency=currency,
                status=BillPaymentStatus.SUCCEEDED,
                provider="stub",
                metadata=metadata or {},
            )

            wallet.refresh_from_db()
            Transaction.objects.create(
                user=user,
                wallet=wallet,
                journal_entry=entry,
                reference=payment.reference,
                transaction_type=TransactionType.PAYMENT,
                direction=LedgerDirection.DEBIT,
                amount=amount,
                currency=currency,
                status=TransactionStatus.SUCCESS,
                balance_after=wallet.balance,
                description=f"Bill payment: {biller.name}",
                metadata={"biller_id": str(biller.pk)},
            )

            transaction.on_commit(
                lambda: _notify(
                    user,
                    "bill_payment",
                    "Bill paid",
                    f"You paid {format_minor(amount, currency)} for {biller.name}.",
                    {"reference": payment.reference},
                )
            )
            return payment

    @staticmethod
    def list_bill_payments(user):
        return BillPayment.objects.filter(user=user).order_by("-created_at")
