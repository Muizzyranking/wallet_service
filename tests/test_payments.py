import pytest
from django.test import Client

from apps.accounts.models import User
from apps.payments.models import (
    Biller,
    BillerStatus,
    PaymentIntent,
    PaymentIntentStatus,
)
from apps.payments.services import MerchantService
from apps.wallet.models import JournalEntry, LedgerDirection
from apps.wallet.services import WalletService

from .helpers import auth, fund_wallet, post_json


def assert_every_entry_is_balanced():
    for entry in JournalEntry.objects.all():
        debits = sum(
            line.amount
            for line in entry.lines.filter(direction=LedgerDirection.DEBIT)
        )
        credits = sum(
            line.amount
            for line in entry.lines.filter(direction=LedgerDirection.CREDIT)
        )
        assert debits == credits, f"Journal entry {entry.reference} is not balanced"


@pytest.mark.django_db
def test_merchant_api_serializes_decimal_fee():
    user = User.objects.create_user(
        email="merchant-api@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    response = post_json(
        client,
        "/api/merchants",
        {"business_name": "API Store", "email": user.email},
        **auth(user),
    )
    assert response.status_code == 200, response.content
    body = response.json()["data"]
    assert body["slug"] == "api-store"
    assert "fee_percent" in body


@pytest.mark.django_db
def test_single_use_payment_link_cannot_be_paid_twice():
    payer = User.objects.create_user(
        email="linkpayer@example.com", password="CorrectHorseBatteryStaple1!"
    )
    merchant_user = User.objects.create_user(
        email="linkmerchant@example.com", password="CorrectHorseBatteryStaple1!"
    )
    fund_wallet(payer, 5_000)
    merchant = MerchantService.create_merchant(
        merchant_user, business_name="Link Store"
    )
    link = MerchantService.create_payment_link(
        merchant, amount=1_000, single_use=True
    )

    client = Client()
    first = post_json(
        client,
        "/api/payments/intents",
        {"payment_link_reference": link.reference},
        **auth(payer),
    )
    second = post_json(
        client,
        "/api/payments/intents",
        {"payment_link_reference": link.reference},
        **auth(payer),
    )
    assert first.status_code == 200
    assert second.status_code == 200

    first_confirm = post_json(
        client,
        f"/api/payments/{first.json()['data']['reference']}/confirm",
        {},
        **auth(payer),
    )
    assert first_confirm.status_code == 200, first_confirm.content

    second_confirm = post_json(
        client,
        f"/api/payments/{second.json()['data']['reference']}/confirm",
        {},
        **auth(payer),
    )
    assert second_confirm.status_code == 400
    assert "no longer active" in second_confirm.json()["message"]


@pytest.mark.django_db
def test_merchant_payment_and_refund():
    payer = User.objects.create_user(
        email="payer@example.com", password="CorrectHorseBatteryStaple1!"
    )
    merchant_user = User.objects.create_user(
        email="merchant@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(payer, 10_000)
    merchant = MerchantService.create_merchant(
        merchant_user,
        business_name="Acme Store",
        fee_percent="2.50",
    )

    client = Client()
    intent_response = post_json(
        client,
        "/api/payments/intents",
        {
            "merchant_slug": merchant.slug,
            "amount": 5_000,
            "currency": "NGN",
            "description": "Order 123",
        },
        **auth(payer),
    )
    assert intent_response.status_code == 200, intent_response.content
    reference = intent_response.json()["data"]["reference"]

    confirm = post_json(
        client,
        f"/api/payments/{reference}/confirm",
        {},
        **auth(payer),
    )
    assert confirm.status_code == 200, confirm.content
    confirmed = confirm.json()["data"]
    assert confirmed["status"] == PaymentIntentStatus.SUCCEEDED
    assert confirmed["fee"] == 125

    wallet.refresh_from_db()
    assert wallet.balance == 5_000
    assert WalletService.ledger_balance(wallet) == 5_000

    refund = post_json(
        client,
        f"/api/payments/{reference}/refund",
        {"reason": "Customer changed mind"},
        **auth(payer),
        HTTP_IDEMPOTENCY_KEY="refund-test-1",
    )
    assert refund.status_code == 200, refund.content
    assert refund.json()["data"]["amount"] == 5_000

    refund_retry = post_json(
        client,
        f"/api/payments/{reference}/refund",
        {"reason": "Customer changed mind"},
        **auth(payer),
        HTTP_IDEMPOTENCY_KEY="refund-test-1",
    )
    assert refund_retry.status_code == 200
    assert refund_retry.json()["data"]["reference"] == refund.json()["data"]["reference"]

    wallet.refresh_from_db()
    assert wallet.balance == 10_000
    assert WalletService.ledger_balance(wallet) == 10_000
    assert PaymentIntent.objects.get(reference=reference).status == (
        PaymentIntentStatus.REFUNDED
    )
    assert_every_entry_is_balanced()


@pytest.mark.django_db
def test_payment_with_zero_merchant_share_is_valid():
    payer = User.objects.create_user(
        email="zerofee@example.com", password="CorrectHorseBatteryStaple1!"
    )
    merchant_user = User.objects.create_user(
        email="allfee@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(payer, 1_000)
    merchant = MerchantService.create_merchant(
        merchant_user,
        business_name="All Fee",
        fee_percent="100.00",
    )

    client = Client()
    intent = post_json(
        client,
        "/api/payments/intents",
        {"merchant_slug": merchant.slug, "amount": 1_000},
        **auth(payer),
    )
    reference = intent.json()["data"]["reference"]

    confirm = post_json(
        client,
        f"/api/payments/{reference}/confirm",
        {},
        **auth(payer),
    )
    assert confirm.status_code == 200, confirm.content
    assert confirm.json()["data"]["fee"] == 1_000

    wallet.refresh_from_db()
    assert wallet.balance == 0
    assert WalletService.ledger_balance(wallet) == 0
    assert_every_entry_is_balanced()


@pytest.mark.django_db
def test_bill_payment_debits_wallet():
    user = User.objects.create_user(
        email="bills@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(user, 3_000)
    Biller.objects.create(
        name="City Power",
        slug="city-power",
        category="electricity",
        status=BillerStatus.ACTIVE,
    )

    client = Client()
    response = post_json(
        client,
        "/api/bills/pay",
        {"biller_slug": "city-power", "amount": 1_200, "currency": "NGN"},
        **auth(user),
        HTTP_IDEMPOTENCY_KEY="bill-test-1",
    )
    assert response.status_code == 200, response.content
    assert response.json()["data"]["status"] == "succeeded"

    wallet.refresh_from_db()
    assert wallet.balance == 1_800
    assert WalletService.ledger_balance(wallet) == 1_800
    assert_every_entry_is_balanced()

    # Replaying the same idempotent request does not debit twice.
    retry = post_json(
        client,
        "/api/bills/pay",
        {"biller_slug": "city-power", "amount": 1_200, "currency": "NGN"},
        **auth(user),
        HTTP_IDEMPOTENCY_KEY="bill-test-1",
    )
    assert retry.status_code == 200
    wallet.refresh_from_db()
    assert wallet.balance == 1_800
