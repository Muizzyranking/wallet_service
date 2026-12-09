from typing import Any

from apps.wallet.models import Transaction, Wallet


def serialize_wallet(wallet: Wallet) -> dict[str, Any]:
    return {
        "id": wallet.pk,
        "currency": wallet.currency,
        "balance": wallet.balance,
        "available_balance": wallet.available_balance,
        "held": wallet.held,
    }


def serialize_transaction(txn: Transaction) -> dict[str, Any]:
    return {
        "id": txn.pk,
        "reference": txn.reference,
        "transaction_type": txn.transaction_type,
        "direction": txn.direction,
        "amount": txn.amount,
        "currency": txn.currency,
        "status": txn.status,
        "balance_after": txn.balance_after,
        "counterparty_wallet_number": txn.counterparty_wallet_number,
        "description": txn.description,
        "created_at": txn.created_at,
    }
