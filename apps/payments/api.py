from django.http import HttpRequest
from ninja import Router

from apps.core.auth import jwt_auth
from apps.core.idempotency import get_cached_response, save_response
from apps.core.pagination import paginate
from apps.core.ratelimit import rate_limit
from apps.core.types import AuthenticatedRequest
from apps.payments.schemas import (
    BillerSchema,
    BillPaymentSchema,
    BillPaySchema,
    MerchantCreateSchema,
    MerchantSchema,
    MerchantUpdateSchema,
    PaymentIntentConfirmSchema,
    PaymentIntentCreateSchema,
    PaymentIntentSchema,
    PaymentLinkCreateSchema,
    PaymentLinkSchema,
    PublicPaymentLinkSchema,
    RefundCreateSchema,
    RefundSchema,
)
from apps.payments.serializers import (
    serialize_bill_payment,
    serialize_merchant,
    serialize_payment_intent,
    serialize_payment_link,
    serialize_refund,
)
from apps.payments.services import BillService, MerchantService, PaymentService
from config.schema import ApiResponse

router = Router(tags=["Payments"])


# ---------------------------------------------------------------------------
# Merchants
# ---------------------------------------------------------------------------
@router.post("/merchants", response=ApiResponse[MerchantSchema], auth=jwt_auth)
def create_merchant(request: AuthenticatedRequest, payload: MerchantCreateSchema):
    merchant = MerchantService.create_merchant(
        request.auth,
        business_name=payload.business_name,
        email=payload.email,
        phone=payload.phone,
    )
    return {"message": "Merchant account created", "data": serialize_merchant(merchant)}


@router.get("/merchants/me", response=ApiResponse[MerchantSchema], auth=jwt_auth)
def get_merchant(request: AuthenticatedRequest):
    merchant = MerchantService.get_merchant(request.auth)
    return {"message": "Merchant fetched", "data": serialize_merchant(merchant)}


@router.patch("/merchants/me", response=ApiResponse[MerchantSchema], auth=jwt_auth)
def update_merchant(request: AuthenticatedRequest, payload: MerchantUpdateSchema):
    merchant = MerchantService.update_merchant(
        request.auth, **payload.model_dump(exclude_none=True)
    )
    return {"message": "Merchant updated", "data": serialize_merchant(merchant)}


@router.post(
    "/merchants/payment-links",
    response=ApiResponse[PaymentLinkSchema],
    auth=jwt_auth,
)
def create_payment_link(request: AuthenticatedRequest, payload: PaymentLinkCreateSchema):
    merchant = MerchantService.get_merchant(request.auth)
    link = MerchantService.create_payment_link(
        merchant,
        amount=payload.amount,
        description=payload.description,
        single_use=payload.single_use,
        expires_at=payload.expires_at,
    )
    return {"message": "Payment link created", "data": serialize_payment_link(link)}


@router.get(
    "/merchants/payment-links",
    response=ApiResponse[list[PaymentLinkSchema]],
    auth=jwt_auth,
)
def list_payment_links(request: AuthenticatedRequest):
    merchant = MerchantService.get_merchant(request.auth)
    queryset = MerchantService.list_links(merchant)
    items, meta = paginate(request, queryset)
    return {
        "message": "Payment links fetched",
        "data": [serialize_payment_link(link) for link in items],
        "meta": meta,
    }


@router.get("/pay/{reference}", response=ApiResponse[PublicPaymentLinkSchema], auth=None)
def get_public_payment_link(request: HttpRequest, reference: str):
    link = MerchantService.get_public_link(reference)
    return {
        "message": "Payment link fetched",
        "data": {
            "reference": link.reference,
            "amount": link.amount,
            "currency": link.currency,
            "description": link.description,
            "merchant_name": link.merchant.business_name,
            "merchant_slug": link.merchant.slug,
            "status": link.status,
            "expires_at": link.expires_at,
        },
    }


# ---------------------------------------------------------------------------
# Payments
# ---------------------------------------------------------------------------
@router.post("/payments/intents", response=ApiResponse[PaymentIntentSchema], auth=jwt_auth)
@rate_limit(scope="payment-intent", limit=30, window_seconds=60)
def create_payment_intent(request: AuthenticatedRequest, payload: PaymentIntentCreateSchema):
    endpoint = "payments.intents.create"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    intent = PaymentService.create_intent(
        request.auth,
        payment_link_reference=payload.payment_link_reference,
        merchant_slug=payload.merchant_slug,
        amount=payload.amount,
        description=payload.description,
    )
    body = {"message": "Payment created", "data": serialize_payment_intent(intent)}
    save_response(request, payload, endpoint, body)
    return body


@router.post(
    "/payments/{reference}/confirm",
    response=ApiResponse[PaymentIntentSchema],
    auth=jwt_auth,
)
def confirm_payment_intent(
    request: AuthenticatedRequest, reference: str, payload: PaymentIntentConfirmSchema
):
    intent = PaymentService.confirm_intent(request.auth, reference, pin=payload.pin)
    return {"message": "Payment successful", "data": serialize_payment_intent(intent)}


@router.get(
    "/payments/{reference}",
    response=ApiResponse[PaymentIntentSchema],
    auth=jwt_auth,
)
def get_payment_intent(request: AuthenticatedRequest, reference: str):
    intent = PaymentService.get_intent(request.auth, reference)
    return {"message": "Payment fetched", "data": serialize_payment_intent(intent)}


@router.get("/payments", response=ApiResponse[list[PaymentIntentSchema]], auth=jwt_auth)
def list_payment_intents(request: AuthenticatedRequest):
    queryset = PaymentService.list_intents(request.auth)
    items, meta = paginate(request, queryset)
    return {
        "message": "Payments fetched",
        "data": [serialize_payment_intent(intent) for intent in items],
        "meta": meta,
    }


@router.post(
    "/payments/{reference}/refund",
    response=ApiResponse[RefundSchema],
    auth=jwt_auth,
)
def refund_payment(
    request: AuthenticatedRequest, reference: str, payload: RefundCreateSchema
):
    endpoint = "payments.refunds"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    refund = PaymentService.refund_intent(
        request.auth,
        reference,
        amount=payload.amount,
        reason=payload.reason,
    )
    body = {"message": "Refund processed", "data": serialize_refund(refund)}
    save_response(request, payload, endpoint, body)
    return body


# ---------------------------------------------------------------------------
# Bills
# ---------------------------------------------------------------------------
@router.get("/bills/providers", response=ApiResponse[list[BillerSchema]], auth=None)
def list_billers(request: HttpRequest):
    billers = BillService.list_billers()
    return {
        "message": "Billers fetched",
        "data": [
            {
                "name": biller.name,
                "slug": biller.slug,
                "category": biller.category,
                "logo_url": biller.logo_url,
            }
            for biller in billers
        ],
    }


@router.post("/bills/pay", response=ApiResponse[BillPaymentSchema], auth=jwt_auth)
@rate_limit(scope="bill-pay", limit=30, window_seconds=60)
def pay_bill(request: AuthenticatedRequest, payload: BillPaySchema):
    endpoint = "payments.bills.pay"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    payment = BillService.pay_bill(
        request.auth,
        biller_slug=payload.biller_slug,
        amount=payload.amount,
        pin=payload.pin,
        metadata=payload.metadata,
    )
    body = {"message": "Bill paid", "data": serialize_bill_payment(payment)}
    save_response(request, payload, endpoint, body)
    return body


@router.get(
    "/bills/payments",
    response=ApiResponse[list[BillPaymentSchema]],
    auth=jwt_auth,
)
def list_bill_payments(request: AuthenticatedRequest):
    queryset = BillService.list_bill_payments(request.auth)
    items, meta = paginate(request, queryset)
    return {
        "message": "Bill payments fetched",
        "data": [serialize_bill_payment(payment) for payment in items],
        "meta": meta,
    }
