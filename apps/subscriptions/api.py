from uuid import UUID

from django.http import HttpRequest
from ninja import Router

from apps.core.auth import jwt_auth
from apps.core.pagination import paginate
from apps.core.ratelimit import rate_limit
from apps.core.types import AuthenticatedRequest
from apps.subscriptions.schemas import (
    MarkPaidSchema,
    ProviderSchema,
    SubscriptionChargeSchema,
    SubscriptionCreateSchema,
    SubscriptionSchema,
    SubscriptionSummarySchema,
    SubscriptionUpdateSchema,
)
from apps.subscriptions.serializers import serialize_subscription
from apps.subscriptions.services import SubscriptionService
from config.schema import ApiResponse

router = Router(tags=["Subscriptions"])


@router.get(
    "/providers", response=ApiResponse[list[ProviderSchema]], auth=None
)
def list_providers(request: HttpRequest):
    providers = SubscriptionService.list_providers()
    return {
        "message": "Providers fetched",
        "data": [
            {
                "name": provider.name,
                "slug": provider.slug,
                "category": provider.category,
                "logo_url": provider.logo_url,
                "website": provider.website,
            }
            for provider in providers
        ],
    }


@router.get("", response=ApiResponse[list[SubscriptionSchema]], auth=jwt_auth)
def list_subscriptions(request: AuthenticatedRequest):
    queryset = SubscriptionService.list_subscriptions(request.auth)
    items, meta = paginate(request, queryset)
    return {
        "message": "Subscriptions fetched",
        "data": [serialize_subscription(subscription) for subscription in items],
        "meta": meta,
    }


@router.post("", response=ApiResponse[SubscriptionSchema], auth=jwt_auth)
@rate_limit(scope="subscription-create", limit=20, window_seconds=3600)
def create_subscription(request: AuthenticatedRequest, payload: SubscriptionCreateSchema):
    subscription = SubscriptionService.create_subscription(
        request.auth,
        provider_slug=payload.provider_slug,
        plan_name=payload.plan_name,
        amount=payload.amount,
        cycle=payload.cycle,
        next_due_date=payload.next_due_date,
        reminder_days=payload.reminder_days,
        auto_reserve=payload.auto_reserve,
        reserve_days_before=payload.reserve_days_before,
    )
    return {
        "message": "Subscription added",
        "data": serialize_subscription(subscription),
    }


@router.get(
    "/summary",
    response=ApiResponse[SubscriptionSummarySchema],
    auth=jwt_auth,
)
def subscription_summary(request: AuthenticatedRequest):
    return {
        "message": "Subscription summary fetched",
        "data": SubscriptionService.summary(request.auth),
    }


@router.get(
    "/upcoming",
    response=ApiResponse[list[SubscriptionSchema]],
    auth=jwt_auth,
)
def upcoming_subscriptions(request: AuthenticatedRequest, days: int = 30):
    subscriptions = SubscriptionService.upcoming(request.auth, days=days)
    return {
        "message": "Upcoming subscriptions fetched",
        "data": [serialize_subscription(subscription) for subscription in subscriptions],
    }


@router.patch(
    "/{subscription_id}",
    response=ApiResponse[SubscriptionSchema],
    auth=jwt_auth,
)
def update_subscription(
    request: AuthenticatedRequest, subscription_id: UUID, payload: SubscriptionUpdateSchema
):
    subscription = SubscriptionService.update_subscription(
        request.auth,
        subscription_id,
        **payload.model_dump(exclude_none=True),
    )
    return {
        "message": "Subscription updated",
        "data": serialize_subscription(subscription),
    }


@router.delete("/{subscription_id}", response=ApiResponse[dict], auth=jwt_auth)
def cancel_subscription(request: AuthenticatedRequest, subscription_id: UUID):
    SubscriptionService.cancel_subscription(request.auth, subscription_id)
    return {"message": "Subscription canceled", "data": {"id": subscription_id}}


@router.post(
    "/{subscription_id}/pause",
    response=ApiResponse[SubscriptionSchema],
    auth=jwt_auth,
)
def pause_subscription(request: AuthenticatedRequest, subscription_id: UUID):
    subscription = SubscriptionService.pause_subscription(
        request.auth, subscription_id
    )
    return {
        "message": "Subscription paused",
        "data": serialize_subscription(subscription),
    }


@router.post(
    "/{subscription_id}/resume",
    response=ApiResponse[SubscriptionSchema],
    auth=jwt_auth,
)
def resume_subscription(request: AuthenticatedRequest, subscription_id: UUID):
    subscription = SubscriptionService.resume_subscription(
        request.auth, subscription_id
    )
    return {
        "message": "Subscription resumed",
        "data": serialize_subscription(subscription),
    }


@router.post(
    "/{subscription_id}/mark-paid",
    response=ApiResponse[SubscriptionChargeSchema],
    auth=jwt_auth,
)
def mark_subscription_paid(
    request: AuthenticatedRequest, subscription_id: UUID, payload: MarkPaidSchema
):
    charge = SubscriptionService.mark_paid(
        request.auth,
        subscription_id,
        paid_from_wallet=payload.paid_from_wallet,
        pin=payload.pin,
    )
    return {
        "message": "Subscription marked as paid",
        "data": {
            "reference": charge.reference,
            "amount": charge.amount,
            "currency": charge.currency,
            "status": charge.status,
            "paid_from_wallet": charge.paid_from_wallet,
            "created_at": charge.created_at,
        },
    }
