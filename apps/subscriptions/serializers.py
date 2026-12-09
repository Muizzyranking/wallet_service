from typing import Any

from apps.subscriptions.models import Subscription


def serialize_subscription(subscription: Subscription) -> dict[str, Any]:
    return {
        "id": subscription.pk,
        "provider_name": subscription.provider.name,
        "provider_slug": subscription.provider.slug,
        "plan_name": subscription.plan_name,
        "amount": subscription.amount,
        "currency": subscription.currency,
        "cycle": subscription.cycle,
        "next_due_date": subscription.next_due_date,
        "reminder_days": subscription.reminder_days,
        "auto_reserve": subscription.auto_reserve,
        "status": subscription.status,
        "created_at": subscription.created_at,
    }
