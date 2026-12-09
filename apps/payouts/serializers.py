from typing import Any

from apps.payouts.models import BankAccount, Withdrawal


def serialize_bank_account(account: BankAccount) -> dict[str, Any]:
    return {
        "id": account.pk,
        "bank_name": account.bank_name,
        "bank_code": account.bank_code,
        "account_number": account.account_number,
        "account_name": account.account_name,
        "currency": account.currency,
        "is_default": account.is_default,
        "is_verified": account.is_verified,
    }


def serialize_withdrawal(withdrawal: Withdrawal) -> dict[str, Any]:
    return {
        "reference": withdrawal.reference,
        "amount": withdrawal.amount,
        "fee": withdrawal.fee,
        "currency": withdrawal.currency,
        "status": withdrawal.status,
        "bank_account_id": withdrawal.bank_account_id,
        "failure_reason": withdrawal.failure_reason,
        "created_at": withdrawal.created_at,
    }
