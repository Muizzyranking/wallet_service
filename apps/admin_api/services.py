from typing import Any

from django.db.models import Q, Sum
from django.utils import timezone

from apps.accounts.models import User, UserProfile
from apps.core.exceptions import NotFound
from apps.notifications.models import Notification
from apps.payments.models import Merchant
from apps.payouts.models import Withdrawal, WithdrawalStatus
from apps.subscriptions.models import Subscription, SubscriptionStatus
from apps.wallet.models import Transaction, TransactionStatus, TransactionType, Wallet
from apps.wallet.services import WalletService


class AdminService:
    @staticmethod
    def overview() -> dict[str, Any]:
        today = timezone.localdate()
        wallet_totals = Wallet.objects.aggregate(
            balance=Sum("balance"),
            held=Sum("held"),
        )
        today_transactions = Transaction.objects.filter(created_at__date=today)
        turnover = today_transactions.filter(
            status=TransactionStatus.SUCCESS
        ).aggregate(total=Sum("amount"))["total"]

        return {
            "users_total": User.objects.count(),
            "users_active": User.objects.filter(is_active=True).count(),
            "wallets_total": Wallet.objects.count(),
            "total_balance": wallet_totals["balance"] or 0,
            "total_held": wallet_totals["held"] or 0,
            "transactions_today": today_transactions.count(),
            "turnover_today": turnover or 0,
            "deposits_today": today_transactions.filter(
                transaction_type=TransactionType.DEPOSIT,
                status=TransactionStatus.SUCCESS,
            ).count(),
            "withdrawals_today": today_transactions.filter(
                transaction_type=TransactionType.WITHDRAWAL,
                status=TransactionStatus.SUCCESS,
            ).count(),
            "pending_withdrawals": Withdrawal.objects.filter(
                status__in=[WithdrawalStatus.PENDING, WithdrawalStatus.PROCESSING]
            ).count(),
            "merchants_total": Merchant.objects.count(),
            "active_subscriptions": Subscription.objects.filter(
                status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE]
            ).count(),
            "unread_notifications": Notification.objects.filter(
                read_at__isnull=True
            ).count(),
        }

    @staticmethod
    def list_users(
        *,
        search: str = "",
        is_active: bool | None = None,
        email_verified: bool | None = None,
    ):
        queryset = (
            User.objects.select_related("profile")
            .annotate(
                wallet_balance=Sum("wallets__balance"),
                wallet_held=Sum("wallets__held"),
            )
            .order_by("-date_joined")
        )
        if search:
            queryset = queryset.filter(
                Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(profile__wallet_number__icontains=search)
            )
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active)
        if email_verified is True:
            queryset = queryset.filter(profile__email_verified_at__isnull=False)
        elif email_verified is False:
            queryset = queryset.filter(profile__email_verified_at__isnull=True)
        return queryset

    @staticmethod
    def get_user(user_id: int) -> User:
        user = (
            User.objects.select_related("profile")
            .annotate(
                wallet_balance=Sum("wallets__balance"),
                wallet_held=Sum("wallets__held"),
            )
            .filter(pk=user_id)
            .first()
        )
        if user is None:
            raise NotFound("User not found")
        return user

    @staticmethod
    def update_user(user_id: int, **fields: Any) -> User:
        user = AdminService.get_user(user_id)
        user_fields = []
        for key, value in fields.items():
            if key in {"is_active", "is_staff"} and value is not None:
                setattr(user, key, value)
                user_fields.append(key)
            if key == "kyc_tier" and value is not None:
                profile, _ = UserProfile.objects.get_or_create(user=user)
                profile.kyc_tier = value
                profile.save(update_fields=["kyc_tier", "updated_at"])
        if user_fields:
            user.save(update_fields=user_fields)
        return AdminService.get_user(user_id)

    @staticmethod
    def list_transactions(
        *,
        user_id: int | None = None,
        status: str | None = None,
        transaction_type: str | None = None,
        reference: str = "",
    ):
        queryset = Transaction.objects.select_related("user").order_by("-created_at")
        if user_id is not None:
            queryset = queryset.filter(user_id=user_id)
        if status:
            queryset = queryset.filter(status=status)
        if transaction_type:
            queryset = queryset.filter(transaction_type=transaction_type)
        if reference:
            queryset = queryset.filter(reference__icontains=reference)
        return queryset

    @staticmethod
    def get_transaction(reference: str) -> Transaction:
        txn = Transaction.objects.select_related("user").filter(reference=reference).first()
        if txn is None:
            raise NotFound("Transaction not found")
        return txn

    @staticmethod
    def list_withdrawals(
        *,
        user_id: int | None = None,
        status: str | None = None,
    ):
        queryset = Withdrawal.objects.select_related("user", "bank_account").order_by(
            "-created_at"
        )
        if user_id is not None:
            queryset = queryset.filter(user_id=user_id)
        if status:
            queryset = queryset.filter(status=status)
        return queryset

    @staticmethod
    def get_withdrawal(reference: str) -> Withdrawal:
        withdrawal = (
            Withdrawal.objects.select_related("user", "bank_account")
            .filter(reference=reference)
            .first()
        )
        if withdrawal is None:
            raise NotFound("Withdrawal not found")
        return withdrawal

    @staticmethod
    def reconcile(*, limit: int = 500) -> dict[str, Any]:
        items = []
        checked = 0
        mismatched = 0
        wallets = (
            Wallet.objects.select_related("user")
            .order_by("pk")[: max(1, min(limit, 2000))]
        )
        for wallet in wallets:
            result = WalletService.reconcile_wallet(wallet)
            checked += 1
            if not result["matches"]:
                mismatched += 1
            items.append(
                {
                    "wallet_id": result["wallet_id"],
                    "user_id": wallet.user_id,
                    "user_email": wallet.user.email,
                    "currency": result["currency"],
                    "cached_balance": result["cached_balance"],
                    "ledger_balance": result["ledger_balance"],
                    "difference": result["difference"],
                    "matches": result["matches"],
                }
            )
        return {"checked": checked, "mismatched": mismatched, "items": items}
