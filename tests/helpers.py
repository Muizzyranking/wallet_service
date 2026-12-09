import json
from typing import Any

from django.test import Client
from ninja_jwt.tokens import RefreshToken

from apps.wallet.constants import Currency
from apps.wallet.models import (
    JournalEntryType,
    LedgerAccountType,
    LedgerDirection,
)
from apps.wallet.services import WalletService


def auth(user) -> dict:
    token: Any = RefreshToken.for_user(user)
    return {"HTTP_AUTHORIZATION": f"Bearer {token.access_token}"}


def post_json(client: Client, path: str, payload: dict, **headers):
    return client.post(
        path,
        data=json.dumps(payload),
        content_type="application/json",
        **headers,
    )


def patch_json(client: Client, path: str, payload: dict, **headers):
    return client.patch(
        path,
        data=json.dumps(payload),
        content_type="application/json",
        **headers,
    )


def fund_wallet(user, amount: int = 10_000, currency: str = Currency.NGN):
    wallet = WalletService.ensure_wallet(user, currency)
    clearing = WalletService.get_system_account(
        f"system:test_clearing:{currency}",
        LedgerAccountType.ASSET,
        currency,
        "Test clearing",
    )
    WalletService.post_entry(
        entry_type=JournalEntryType.DEPOSIT,
        lines=[
            {
                "account": clearing,
                "direction": LedgerDirection.DEBIT,
                "amount": amount,
            },
            {
                "account": wallet.ledger_account,
                "direction": LedgerDirection.CREDIT,
                "amount": amount,
            },
        ],
        description="Test funding",
    )
    wallet.refresh_from_db()
    return wallet
