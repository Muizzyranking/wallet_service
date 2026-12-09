from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from apps.accounts.models import User
from apps.subscriptions.models import (
    ProviderStatus,
    ReserveStatus,
    Subscription,
    SubscriptionProvider,
    SubscriptionReserve,
)
from apps.subscriptions.services import SubscriptionService
from apps.wallet.services import WalletService

from .helpers import auth, fund_wallet, post_json


@pytest.mark.django_db
def test_subscription_summary_reserve_and_mark_paid_from_wallet():
    user = User.objects.create_user(
        email="subscriber@example.com", password="CorrectHorseBatteryStaple1!"
    )
    wallet = fund_wallet(user, 5_000)
    provider = SubscriptionProvider.objects.create(
        name="Streamly",
        slug="streamly",
        category="entertainment",
        status=ProviderStatus.ACTIVE,
    )
    due = timezone.localdate() + timedelta(days=2)

    client = Client()
    created = post_json(
        client,
        "/api/subscriptions",
        {
            "provider_slug": provider.slug,
            "plan_name": "Premium",
            "amount": 2_000,
            "currency": "NGN",
            "cycle": "monthly",
            "next_due_date": str(due),
            "reminder_days": [7, 3, 1],
            "auto_reserve": True,
            "reserve_days_before": 3,
        },
        **auth(user),
    )
    assert created.status_code == 200, created.content
    subscription_id = created.json()["data"]["id"]

    summary = client.get("/api/subscriptions/summary", **auth(user))
    assert summary.status_code == 200, summary.content
    summary_data = summary.json()["data"]
    assert summary_data["currency"] == "NGN"
    assert summary_data["monthly_total"] == 2_000
    assert summary_data["upcoming_total"] == 2_000
    assert summary_data["available_balance"] == 5_000
    assert summary_data["shortfall"] == 0
    assert summary_data["count"] == 1

    upcoming = client.get("/api/subscriptions/upcoming", **auth(user))
    assert upcoming.status_code == 200, upcoming.content
    assert len(upcoming.json()["data"]) == 1

    assert SubscriptionService.reserve_due_subscriptions() == 1
    wallet.refresh_from_db()
    assert wallet.held == 2_000
    assert wallet.available_balance == 3_000
    reserve = SubscriptionReserve.objects.get(subscription_id=subscription_id)
    assert reserve.status == ReserveStatus.ACTIVE

    paid = post_json(
        client,
        f"/api/subscriptions/{subscription_id}/mark-paid",
        {"paid_from_wallet": True},
        **auth(user),
    )
    assert paid.status_code == 200, paid.content
    assert paid.json()["data"]["status"] == "succeeded"
    assert paid.json()["data"]["paid_from_wallet"] is True

    wallet.refresh_from_db()
    reserve.refresh_from_db()
    assert wallet.balance == 3_000
    assert wallet.held == 0
    assert wallet.available_balance == 3_000
    assert WalletService.ledger_balance(wallet) == 3_000
    assert reserve.status == ReserveStatus.CAPTURED

    subscription = Subscription.objects.get(id=subscription_id)
    assert subscription.next_due_date > due
    assert subscription.status == "active"
