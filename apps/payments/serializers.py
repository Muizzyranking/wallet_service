from typing import Any

from apps.payments.models import (
    BillPayment,
    Merchant,
    PaymentIntent,
    PaymentLink,
    Refund,
)


def serialize_merchant(merchant: Merchant) -> dict[str, Any]:
    return {
        "id": merchant.pk,
        "business_name": merchant.business_name,
        "slug": merchant.slug,
        "email": merchant.email,
        "phone": merchant.phone,
        "logo_url": merchant.logo_url,
        "status": merchant.status,
        "fee_percent": merchant.fee_percent,
        "created_at": merchant.created_at,
    }


def serialize_payment_link(link: PaymentLink) -> dict[str, Any]:
    return {
        "reference": link.reference,
        "amount": link.amount,
        "currency": link.currency,
        "description": link.description,
        "status": link.status,
        "single_use": link.single_use,
        "expires_at": link.expires_at,
        "created_at": link.created_at,
    }


def serialize_payment_intent(intent: PaymentIntent) -> dict[str, Any]:
    return {
        "reference": intent.reference,
        "amount": intent.amount,
        "fee": intent.fee,
        "currency": intent.currency,
        "status": intent.status,
        "merchant_name": intent.merchant.business_name,
        "description": intent.description,
        "created_at": intent.created_at,
        "paid_at": intent.paid_at,
    }


def serialize_bill_payment(payment: BillPayment) -> dict[str, Any]:
    return {
        "reference": payment.reference,
        "biller_name": payment.biller.name,
        "amount": payment.amount,
        "currency": payment.currency,
        "status": payment.status,
        "created_at": payment.created_at,
    }


def serialize_refund(refund: Refund) -> dict[str, Any]:
    return {
        "reference": refund.reference,
        "amount": refund.amount,
        "currency": refund.currency,
        "status": refund.status,
        "reason": refund.reason,
        "created_at": refund.created_at,
    }
