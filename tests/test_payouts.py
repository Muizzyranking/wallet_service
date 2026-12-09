import pytest
from django.conf import settings
from django.test import Client

from apps.accounts.models import User
from apps.core.exceptions import APIException
from apps.payouts.services import PayoutService

from .helpers import auth, fund_wallet, post_json


@pytest.mark.django_db
def test_withdrawals_are_gated_off():
    user = User.objects.create_user(
        email="payout@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    response = post_json(
        client,
        "/api/payouts/withdrawals",
        {
            "bank_account_id": "00000000-0000-0000-0000-000000000001",
            "amount": 1_000,
            "currency": "NGN",
        },
        **auth(user),
    )
    assert response.status_code == 503
    body = response.json()
    assert body["data"] is None
    assert "not enabled" in body["message"].lower()


@pytest.mark.django_db
def test_bank_accounts_only_support_ngn():
    user = User.objects.create_user(
        email="usd-payout@example.com", password="CorrectHorseBatteryStaple1!"
    )
    with pytest.raises(APIException):
        PayoutService.add_bank_account(
            user,
            bank_code="058",
            account_number="0123456789",
            currency="USD",
        )

    client = Client()
    listed = client.get("/api/payouts/bank-accounts", **auth(user))
    assert listed.status_code == 200
    assert listed.json()["data"] == []


@pytest.mark.django_db
def test_test_mode_withdrawal_debits_wallet_and_completes(monkeypatch):
    monkeypatch.setattr(settings, "PAYOUTS_ENABLED", False)
    monkeypatch.setattr(settings, "PAYOUTS_TEST_MODE", True)

    user = User.objects.create_user(
        email="test-payout@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(user, 5_000)
    client = Client()

    added = post_json(
        client,
        "/api/payouts/bank-accounts",
        {
            "bank_code": "000",
            "account_number": "0123456789",
            "bank_name": "Test Bank",
        },
        **auth(user),
    )
    assert added.status_code == 200, added.content
    account_id = added.json()["data"]["id"]

    response = post_json(
        client,
        "/api/payouts/withdrawals",
        {"bank_account_id": account_id, "amount": 1_000},
        **auth(user),
    )
    assert response.status_code == 200, response.content
    body = response.json()["data"]
    assert body["status"] == "paid"

    wallet.refresh_from_db()
    assert wallet.balance == 4_000
