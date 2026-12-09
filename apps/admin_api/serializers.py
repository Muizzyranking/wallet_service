from typing import Any

from apps.accounts.models import User
from apps.payouts.models import Withdrawal
from apps.wallet.models import Transaction, Wallet


def serialize_admin_user(user: User) -> dict[str, Any]:
    profile = getattr(user, "profile", None)
    balance = getattr(user, "wallet_balance", None)
    held = getattr(user, "wallet_held", None)
    if balance is None or held is None:
        wallet = Wallet.objects.filter(user=user).first()
        balance = wallet.balance if wallet else 0
        held = wallet.held if wallet else 0

    return {
        "id": user.pk,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "phone": user.phone,
        "wallet_number": profile.wallet_number if profile else None,
        "email_verified": bool(profile and profile.email_verified_at),
        "kyc_tier": profile.kyc_tier if profile else 0,
        "is_active": user.is_active,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "balance": balance or 0,
        "held": held or 0,
        "created_at": user.date_joined,
    }


def serialize_admin_transaction(txn: Transaction) -> dict[str, Any]:
    return {
        "id": txn.pk,
        "reference": txn.reference,
        "user_id": txn.user_id,
        "user_email": txn.user.email,
        "transaction_type": txn.transaction_type,
        "direction": txn.direction,
        "amount": txn.amount,
        "currency": txn.currency,
        "status": txn.status,
        "balance_after": txn.balance_after,
        "description": txn.description,
        "created_at": txn.created_at,
    }


def serialize_admin_withdrawal(withdrawal: Withdrawal) -> dict[str, Any]:
    return {
        "reference": withdrawal.reference,
        "user_id": withdrawal.user_id,
        "user_email": withdrawal.user.email,
        "amount": withdrawal.amount,
        "fee": withdrawal.fee,
        "currency": withdrawal.currency,
        "status": withdrawal.status,
        "bank_account_id": withdrawal.bank_account_id,
        "bank_name": withdrawal.bank_account.bank_name,
        "failure_reason": withdrawal.failure_reason,
        "created_at": withdrawal.created_at,
    }
