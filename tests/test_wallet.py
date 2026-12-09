import pytest
from django.test import Client

from apps.accounts.models import User
from apps.core.exceptions import APIException
from apps.wallet.models import Transaction
from apps.wallet.services import WalletService

from .helpers import auth, fund_wallet, post_json


@pytest.mark.django_db
def test_transfer_moves_money_and_keeps_ledger_balanced():
    sender = User.objects.create_user(
        email="sender@example.com", password="CorrectHorseBatteryStaple1!"
    )
    recipient = User.objects.create_user(
        email="recipient@example.com", password="CorrectHorseBatteryStaple1!"
    )
    sender_wallet = fund_wallet(sender, 10_000)
    recipient_wallet = WalletService.ensure_wallet(recipient)

    client = Client()
    response = post_json(
        client,
        "/api/wallet/transfers",
        {
            "wallet_number": recipient.wallet_number,
            "amount": 2_500,
            "currency": "NGN",
            "note": "Lunch",
        },
        **auth(sender),
        HTTP_IDEMPOTENCY_KEY="transfer-test-1",
    )

    assert response.status_code == 200, response.content
    body = response.json()
    assert body["data"]["status"] == "success"

    sender_wallet.refresh_from_db()
    recipient_wallet.refresh_from_db()
    assert sender_wallet.balance == 7_500
    assert recipient_wallet.balance == 2_500
    assert WalletService.ledger_balance(sender_wallet) == sender_wallet.balance
    assert WalletService.ledger_balance(recipient_wallet) == recipient_wallet.balance

    # Same idempotency key + same body returns the cached response.
    retry = post_json(
        client,
        "/api/wallet/transfers",
        {
            "wallet_number": recipient.wallet_number,
            "amount": 2_500,
            "currency": "NGN",
            "note": "Lunch",
        },
        **auth(sender),
        HTTP_IDEMPOTENCY_KEY="transfer-test-1",
    )
    assert retry.status_code == 200
    assert retry.json()["data"]["reference"] == body["data"]["reference"]
    assert Transaction.objects.filter(
        user=sender, transaction_type="transfer_out"
    ).count() == 1


@pytest.mark.django_db
def test_transfer_rejects_insufficient_balance():
    sender = User.objects.create_user(
        email="broke@example.com", password="CorrectHorseBatteryStaple1!"
    )
    recipient = User.objects.create_user(
        email="rich@example.com", password="CorrectHorseBatteryStaple1!"
    )
    WalletService.ensure_wallet(sender)
    WalletService.ensure_wallet(recipient)

    client = Client()
    response = post_json(
        client,
        "/api/wallet/transfers",
        {
            "wallet_number": recipient.wallet_number,
            "amount": 500,
            "currency": "NGN",
        },
        **auth(sender),
    )
    assert response.status_code == 400
    body = response.json()
    assert body["data"] is None
    assert "Insufficient" in body["message"]


@pytest.mark.django_db
def test_user_has_one_naira_wallet_and_usd_is_rejected():
    user = User.objects.create_user(
        email="naira@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(user, 1_000)

    client = Client()
    response = client.get("/api/wallet/", **auth(user))
    assert response.status_code == 200
    wallets = response.json()["data"]
    assert len(wallets) == 1
    assert wallets[0]["currency"] == "NGN"
    assert wallets[0]["balance"] == 1_000
    assert WalletService.ledger_balance(wallet) == 1_000

    with pytest.raises(APIException):
        WalletService.ensure_wallet(user, "USD")
