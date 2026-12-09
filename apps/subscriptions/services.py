import logging
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from dateutil.relativedelta import relativedelta
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from apps.accounts.services import require_transaction_pin
from apps.core.email import EmailService
from apps.core.exceptions import APIException, NotFound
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
    BillingCycle,
    ChargeStatus,
    ProviderStatus,
    ReserveStatus,
    Subscription,
    SubscriptionCharge,
    SubscriptionProvider,
    SubscriptionReserve,
    SubscriptionStatus,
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
            send_email=False,
        )
    except Exception:  # noqa: BLE001
        logger.warning("Failed to send subscription notification", exc_info=True)


def _monthly_amount(amount: int, cycle: str) -> int:
    if cycle == BillingCycle.WEEKLY:
        return int(Decimal(amount) * Decimal(52) / Decimal(12))
    if cycle == BillingCycle.QUARTERLY:
        return int(Decimal(amount) / Decimal(3))
    if cycle == BillingCycle.YEARLY:
        return int(Decimal(amount) / Decimal(12))
    return amount


def _next_due_date(current: date, cycle: str) -> date:
    if cycle == BillingCycle.WEEKLY:
        return current + timedelta(days=7)
    if cycle == BillingCycle.QUARTERLY:
        return current + relativedelta(months=3)
    if cycle == BillingCycle.YEARLY:
        return current + relativedelta(years=1)
    return current + relativedelta(months=1)


class SubscriptionService:
    @staticmethod
    def list_providers() -> list[SubscriptionProvider]:
        return list(
            SubscriptionProvider.objects.filter(status=ProviderStatus.ACTIVE)
        )

    @staticmethod
    def list_subscriptions(user):
        return Subscription.objects.filter(user=user).select_related("provider")

    @staticmethod
    def get_subscription(user, subscription_id: UUID) -> Subscription:
        subscription = (
            Subscription.objects.select_related("provider")
            .filter(user=user, id=subscription_id)
            .first()
        )
        if subscription is None:
            raise NotFound("Subscription not found")
        return subscription

    @staticmethod
    def create_subscription(
        user,
        *,
        provider_slug: str,
        plan_name: str = "",
        amount: int,
        currency: str = Currency.NGN,
        cycle: str = BillingCycle.MONTHLY,
        next_due_date: date,
        reminder_days: list[int] | None = None,
        auto_reserve: bool = True,
        reserve_days_before: int = 3,
    ) -> Subscription:
        currency = validate_currency(currency)
        if amount <= 0:
            raise APIException("Amount must be greater than zero", 400)
        if cycle not in BillingCycle.values:
            raise APIException("Invalid billing cycle", 400)

        provider = SubscriptionProvider.objects.filter(
            slug=provider_slug, status=ProviderStatus.ACTIVE
        ).first()
        if provider is None:
            raise NotFound("Subscription provider not found")

        return Subscription.objects.create(
            user=user,
            provider=provider,
            plan_name=plan_name,
            amount=amount,
            currency=currency,
            cycle=cycle,
            next_due_date=next_due_date,
            reminder_days=reminder_days or [7, 3, 1],
            auto_reserve=auto_reserve,
            reserve_days_before=max(0, reserve_days_before),
        )

    @staticmethod
    def update_subscription(user, subscription_id: UUID, **fields) -> Subscription:
        subscription = SubscriptionService.get_subscription(user, subscription_id)
        allowed = {
            "plan_name",
            "amount",
            "currency",
            "cycle",
            "next_due_date",
            "reminder_days",
            "auto_reserve",
            "reserve_days_before",
            "status",
        }
        for key, value in fields.items():
            if key in allowed and value is not None:
                if key == "currency":
                    value = validate_currency(value)
                if key == "cycle" and value not in BillingCycle.values:
                    raise APIException("Invalid billing cycle", 400)
                setattr(subscription, key, value)
        subscription.save()
        return subscription

    @staticmethod
    def cancel_subscription(user, subscription_id: UUID) -> None:
        subscription = SubscriptionService.get_subscription(user, subscription_id)
        subscription.status = SubscriptionStatus.CANCELED
        subscription.save(update_fields=["status", "updated_at"])
        SubscriptionService._release_active_reserves(subscription)

    @staticmethod
    def pause_subscription(user, subscription_id: UUID) -> Subscription:
        subscription = SubscriptionService.get_subscription(user, subscription_id)
        subscription.status = SubscriptionStatus.PAUSED
        subscription.save(update_fields=["status", "updated_at"])
        SubscriptionService._release_active_reserves(subscription)
        return subscription

    @staticmethod
    def resume_subscription(user, subscription_id: UUID) -> Subscription:
        subscription = SubscriptionService.get_subscription(user, subscription_id)
        subscription.status = SubscriptionStatus.ACTIVE
        subscription.save(update_fields=["status", "updated_at"])
        return subscription

    @staticmethod
    def _release_active_reserves(subscription: Subscription) -> None:
        for reserve in SubscriptionReserve.objects.filter(
            subscription=subscription, status=ReserveStatus.ACTIVE
        ):
            try:
                WalletService.release_hold(reserve.hold_reference)
            except Exception:  # noqa: BLE001
                logger.warning("Could not release hold %s", reserve.hold_reference, exc_info=True)
            reserve.status = ReserveStatus.RELEASED
            reserve.released_at = timezone.now()
            reserve.save(update_fields=["status", "released_at"])

    @staticmethod
    def summary(user) -> dict[str, Any]:
        today = timezone.localdate()
        upcoming_cutoff = today + timedelta(days=30)
        subscriptions = Subscription.objects.filter(
            user=user,
            currency=Currency.NGN,
            status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE],
        )
        if not subscriptions.exists():
            wallet = Wallet.objects.filter(user=user, currency=Currency.NGN).first()
            available = wallet.available_balance if wallet else 0
            return {
                "currency": Currency.NGN,
                "monthly_total": 0,
                "upcoming_total": 0,
                "available_balance": available,
                "shortfall": 0,
                "count": 0,
            }

        monthly_total = sum(
            _monthly_amount(subscription.amount, subscription.cycle)
            for subscription in subscriptions
        )
        upcoming_total = sum(
            subscription.amount
            for subscription in subscriptions
            if subscription.next_due_date <= upcoming_cutoff
        )
        wallet = Wallet.objects.filter(user=user, currency=Currency.NGN).first()
        available = wallet.available_balance if wallet else 0
        return {
            "currency": Currency.NGN,
            "monthly_total": monthly_total,
            "upcoming_total": upcoming_total,
            "available_balance": available,
            "shortfall": max(0, upcoming_total - available),
            "count": subscriptions.count(),
        }

    @staticmethod
    def upcoming(user, days: int = 30) -> list[Subscription]:
        cutoff = timezone.localdate() + timedelta(days=days)
        return list(
            Subscription.objects.select_related("provider")
            .filter(
                user=user,
                status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE],
                next_due_date__lte=cutoff,
            )
            .order_by("next_due_date")
        )

    @staticmethod
    def reserve_due_subscriptions() -> int:
        today = timezone.localdate()
        created = 0
        subscriptions = Subscription.objects.select_related("user", "provider").filter(
            status=SubscriptionStatus.ACTIVE,
            auto_reserve=True,
            next_due_date__lte=today + timedelta(days=30),
        )

        for subscription in subscriptions:
            cutoff = today + timedelta(days=subscription.reserve_days_before)
            if subscription.next_due_date > cutoff:
                continue
            if SubscriptionReserve.objects.filter(
                subscription=subscription, status=ReserveStatus.ACTIVE
            ).exists():
                continue

            wallet = WalletService.get_wallet(subscription.user, subscription.currency)
            try:
                hold = WalletService.create_hold(
                    wallet,
                    subscription.amount,
                    reference=generate_reference("SUBHOLD"),
                    reason=f"subscription:{subscription.pk}",
                    expires_at=timezone.make_aware(
                        datetime.combine(subscription.next_due_date, time.min)
                    ),
                    metadata={"subscription_id": str(subscription.pk)},
                )
                SubscriptionReserve.objects.create(
                    subscription=subscription,
                    reference=generate_reference("SUBRES"),
                    hold_reference=hold.reference,
                    amount=subscription.amount,
                    currency=subscription.currency,
                )
                created += 1
            except APIException:
                shortfall = max(0, subscription.amount - wallet.available_balance)
                _notify(
                    subscription.user,
                    "low_balance",
                    "Not enough for an upcoming subscription",
                    f"You are short by {format_minor(shortfall, subscription.currency)} for {subscription.provider.name}.",
                    {"subscription_id": str(subscription.pk)},
                )
                EmailService.send_low_balance_email(
                    subscription.user,
                    required_minor=subscription.amount,
                    available_minor=wallet.available_balance,
                    currency=subscription.currency,
                )

        return created

    @staticmethod
    def send_reminders() -> int:
        today = timezone.localdate()
        sent = 0
        subscriptions = Subscription.objects.select_related("user", "provider").filter(
            status=SubscriptionStatus.ACTIVE
        )

        for subscription in subscriptions:
            days_until = (subscription.next_due_date - today).days
            if days_until < 0 or days_until not in (subscription.reminder_days or []):
                continue

            cache_key = (
                f"sub-reminder:{subscription.pk}:{subscription.next_due_date}:{days_until}"
            )
            if not cache.add(cache_key, 1, timeout=60 * 60 * 24):
                continue

            wallet = Wallet.objects.filter(
                user=subscription.user, currency=subscription.currency
            ).first()
            available = wallet.available_balance if wallet else 0
            shortfall = max(0, subscription.amount - available)

            _notify(
                subscription.user,
                "subscription_reminder",
                f"{subscription.provider.name} is due soon",
                f"{format_minor(subscription.amount, subscription.currency)} is due in {days_until} day(s).",
                {"subscription_id": str(subscription.pk)},
            )
            EmailService.send_subscription_reminder_email(
                subscription.user,
                provider_name=subscription.provider.name,
                amount_minor=subscription.amount,
                currency=subscription.currency,
                due_date=str(subscription.next_due_date),
                days_until_due=days_until,
                shortfall_minor=shortfall,
            )
            sent += 1

        return sent

    @staticmethod
    def mark_paid(
        user,
        subscription_id: UUID,
        *,
        paid_from_wallet: bool = False,
        pin: str | None = None,
    ) -> SubscriptionCharge:
        subscription = SubscriptionService.get_subscription(user, subscription_id)
        if subscription.status not in {
            SubscriptionStatus.ACTIVE,
            SubscriptionStatus.PAST_DUE,
        }:
            raise APIException("This subscription is not active", 400)

        reserve = SubscriptionReserve.objects.filter(
            subscription=subscription, status=ReserveStatus.ACTIVE
        ).first()

        with transaction.atomic():
            charge = SubscriptionCharge.objects.create(
                subscription=subscription,
                reference=generate_reference("SUBCHG"),
                amount=subscription.amount,
                currency=subscription.currency,
                paid_from_wallet=paid_from_wallet,
            )

            if paid_from_wallet:
                require_transaction_pin(user, pin)
                wallet = WalletService.get_wallet(user, subscription.currency)
                wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)

                # A reserve is a hold on the same funds. Capture it before
                # debiting so the available balance is not reduced twice.
                if reserve is not None:
                    WalletService.capture_hold(reserve.hold_reference)
                    reserve.status = ReserveStatus.CAPTURED
                    reserve.captured_at = timezone.now()
                    reserve.save(update_fields=["status", "captured_at"])
                    wallet.refresh_from_db()

                if wallet.available_balance < subscription.amount:
                    charge.status = ChargeStatus.FAILED
                    charge.failure_reason = "Insufficient balance"
                    charge.save(update_fields=["status", "failure_reason", "updated_at"])
                    raise APIException("Insufficient balance", 400)

                clearing = WalletService.get_system_account(
                    f"system:subscription_clearing:{subscription.currency}",
                    LedgerAccountType.ASSET,
                    subscription.currency,
                    "Subscription clearing",
                )
                entry = WalletService.post_entry(
                    entry_type=JournalEntryType.SUBSCRIPTION,
                    lines=[
                        {
                            "account": wallet.ledger_account,
                            "direction": LedgerDirection.DEBIT,
                            "amount": subscription.amount,
                        },
                        {
                            "account": clearing,
                            "direction": LedgerDirection.CREDIT,
                            "amount": subscription.amount,
                        },
                    ],
                    reference=generate_reference("JE"),
                    description=f"Subscription: {subscription.provider.name}",
                    metadata={"subscription_id": str(subscription.pk)},
                    created_by=user,
                )
                wallet.refresh_from_db()
                Transaction.objects.create(
                    user=user,
                    wallet=wallet,
                    journal_entry=entry,
                    reference=charge.reference,
                    transaction_type=TransactionType.SUBSCRIPTION,
                    direction=LedgerDirection.DEBIT,
                    amount=subscription.amount,
                    currency=subscription.currency,
                    status=TransactionStatus.SUCCESS,
                    balance_after=wallet.balance,
                    description=f"Subscription: {subscription.provider.name}",
                    metadata={"subscription_id": str(subscription.pk)},
                )

            if reserve is not None and not paid_from_wallet:
                WalletService.release_hold(reserve.hold_reference)
                reserve.status = ReserveStatus.RELEASED
                reserve.released_at = timezone.now()
                reserve.save(update_fields=["status", "released_at"])

            charge.status = ChargeStatus.SUCCEEDED
            charge.transaction_reference = charge.reference
            charge.save(
                update_fields=[
                    "status",
                    "transaction_reference",
                    "updated_at",
                ]
            )

            subscription.next_due_date = _next_due_date(
                subscription.next_due_date, subscription.cycle
            )
            subscription.status = SubscriptionStatus.ACTIVE
            subscription.save(update_fields=["next_due_date", "status", "updated_at"])

            transaction.on_commit(
                lambda: _notify(
                    user,
                    "subscription_paid",
                    "Subscription recorded",
                    f"{subscription.provider.name} has been marked as paid.",
                    {"subscription_id": str(subscription.pk)},
                )
            )
            return charge
