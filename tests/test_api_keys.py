import pytest
from django.test import Client

from apps.accounts.models import User

from .helpers import auth, fund_wallet, post_json


@pytest.mark.django_db
def test_api_key_permissions_are_enforced_on_wallet_endpoints():
    user = User.objects.create_user(
        email="apikey@example.com", password="CorrectHorseBatteryStaple1!"
    )
    recipient = User.objects.create_user(
        email="apikey-recipient@example.com", password="CorrectHorseBatteryStaple1!"
    )
    fund_wallet(user, 1_000)
    client = Client()

    created = post_json(
        client,
        "/api/api-keys/create",
        {"name": "read-only", "permissions": ["read"], "expiry": "1H"},
        **auth(user),
    )
    assert created.status_code == 200, created.content
    read_key = created.json()["data"]["api_key"]

    wallets = client.get("/api/wallet/", HTTP_X_API_KEY=read_key)
    assert wallets.status_code == 200, wallets.content

    denied = post_json(
        client,
        "/api/wallet/transfers",
        {
            "wallet_number": recipient.wallet_number,
            "amount": 100,
            "currency": "NGN",
        },
        HTTP_X_API_KEY=read_key,
    )
    assert denied.status_code == 403
    assert "transfer" in denied.json()["message"]

    created = post_json(
        client,
        "/api/api-keys/create",
        {"name": "transfer", "permissions": ["transfer", "read"], "expiry": "1H"},
        **auth(user),
    )
    transfer_key = created.json()["data"]["api_key"]

    allowed = post_json(
        client,
        "/api/wallet/transfers",
        {
            "wallet_number": recipient.wallet_number,
            "amount": 100,
            "currency": "NGN",
        },
        HTTP_X_API_KEY=transfer_key,
    )
    assert allowed.status_code == 200, allowed.content
