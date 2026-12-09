import pytest
from django.test import Client
from pyotp.totp import TOTP

from apps.accounts.models import User

from .helpers import auth, fund_wallet, post_json


@pytest.mark.django_db
def test_transaction_pin_is_required_once_set():
    sender = User.objects.create_user(
        email="pin-sender@example.com", password="CorrectHorseBatteryStaple1!"
    )
    recipient = User.objects.create_user(
        email="pin-recipient@example.com", password="CorrectHorseBatteryStaple1!"
    )
    fund_wallet(sender, 1_000)
    client = Client()

    set_pin = post_json(client, "/api/auth/pin", {"pin": "1234"}, **auth(sender))
    assert set_pin.status_code == 200, set_pin.content

    payload = {
        "wallet_number": recipient.wallet_number,
        "amount": 100,
        "currency": "NGN",
    }
    missing = post_json(client, "/api/wallet/transfers", payload, **auth(sender))
    assert missing.status_code == 400
    assert "PIN" in missing.json()["message"]

    wrong = post_json(
        client,
        "/api/wallet/transfers",
        {**payload, "pin": "9999"},
        **auth(sender),
    )
    assert wrong.status_code == 403
    assert "Incorrect" in wrong.json()["message"]

    correct = post_json(
        client,
        "/api/wallet/transfers",
        {**payload, "pin": "1234"},
        **auth(sender),
    )
    assert correct.status_code == 200, correct.content


@pytest.mark.django_db
def test_two_factor_setup_enable_and_login_challenge():
    user = User.objects.create_user(
        email="twofactor@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    setup = post_json(client, "/api/auth/2fa/setup", {}, **auth(user))
    assert setup.status_code == 200, setup.content
    secret = setup.json()["data"]["secret"]
    assert setup.json()["data"]["qr_code"].startswith("data:image/png;base64,")

    code = TOTP(secret).now()
    enabled = post_json(
        client, "/api/auth/2fa/enable", {"code": code}, **auth(user)
    )
    assert enabled.status_code == 200, enabled.content
    assert len(enabled.json()["data"]["recovery_codes"]) == 10

    login = post_json(
        client,
        "/api/auth/login",
        {"email": user.email, "password": "CorrectHorseBatteryStaple1!"},
    )
    assert login.status_code == 200, login.content
    login_data = login.json()["data"]
    assert login_data["requires_2fa"] is True
    assert login_data["challenge"]
    assert login_data["access"] is None

    verified = post_json(
        client,
        "/api/auth/2fa/verify",
        {"challenge": login_data["challenge"], "code": code},
    )
    assert verified.status_code == 200, verified.content
    assert verified.json()["data"]["access"]
