import json
import logging

from django.http import HttpRequest
from django.views.decorators.csrf import csrf_exempt
from ninja import Router

from apps.core.auth import jwt_or_api_key
from apps.core.exceptions import APIException
from apps.core.idempotency import get_cached_response, save_response
from apps.core.pagination import paginate
from apps.core.ratelimit import rate_limit
from apps.core.types import AuthenticatedRequest
from apps.wallet.schemas import (
    DepositResponseSchema,
    DepositSchema,
    DepositStatusSchema,
    TransactionSchema,
    TransferResponseSchema,
    TransferSchema,
    WalletSchema,
    WebhookResponseSchema,
)
from apps.wallet.serializers import serialize_transaction, serialize_wallet
from apps.wallet.services import WalletService
from apps.wallet.webhook import PaystackWebhookValidator, process_paystack_event
from config.schema import ApiResponse

logger = logging.getLogger(__name__)

router = Router(tags=["Wallet"])


@router.get("", response=ApiResponse[list[WalletSchema]], auth=jwt_or_api_key("read"))
def list_wallets(request: AuthenticatedRequest):
    return {
        "message": "Wallets fetched",
        "data": WalletService.list_wallets(request.auth),
    }


@router.get("/balance", response=ApiResponse[WalletSchema], auth=jwt_or_api_key("read"))
def get_balance(request: AuthenticatedRequest):
    wallet = WalletService.get_wallet(request.auth)
    return {
        "message": "Balance fetched",
        "data": serialize_wallet(wallet),
    }


@router.get(
    "/transactions",
    response=ApiResponse[list[TransactionSchema]],
    auth=jwt_or_api_key("read"),
)
def get_transactions(
    request: AuthenticatedRequest,
    page: int = 1,
    page_size: int = 20,
):
    queryset = WalletService.get_transactions(request.auth)
    items, meta = paginate(request, queryset)
    return {
        "message": "Transactions fetched",
        "data": [serialize_transaction(txn) for txn in items],
        "meta": meta,
    }


@router.post(
    "/deposits",
    response=ApiResponse[DepositResponseSchema],
    auth=jwt_or_api_key("deposit"),
)
@rate_limit(scope="deposit", limit=20, window_seconds=60)
def initiate_deposit(request: AuthenticatedRequest, payload: DepositSchema):
    endpoint = "wallet.deposits"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    txn = WalletService.initiate_deposit(
        request.auth,
        amount=payload.amount,
        callback_url=payload.callback_url,
    )
    body = {
        "message": "Deposit initialized",
        "data": {
            "reference": txn.reference,
            "authorization_url": txn.authorization_url or "",
            "amount": txn.amount,
            "currency": txn.currency,
            "status": txn.status,
        },
    }
    save_response(request, payload, endpoint, body)
    return body


@router.get(
    "/deposits/{reference}",
    response=ApiResponse[DepositStatusSchema],
    auth=jwt_or_api_key("read"),
)
def deposit_status(request: AuthenticatedRequest, reference: str):
    txn = WalletService.get_transaction(request.auth, reference)
    if txn.transaction_type != "deposit":
        raise APIException("Transaction is not a deposit", 400)
    return {
        "message": "Deposit status fetched",
        "data": {
            "reference": txn.reference,
            "status": txn.status,
            "amount": txn.amount,
            "currency": txn.currency,
        },
    }


@router.post(
    "/transfers",
    response=ApiResponse[TransferResponseSchema],
    auth=jwt_or_api_key("transfer"),
)
@rate_limit(scope="transfer", limit=30, window_seconds=60)
def transfer(request: AuthenticatedRequest, payload: TransferSchema):
    endpoint = "wallet.transfers"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    txn = WalletService.transfer(
        sender=request.auth,
        recipient_wallet_number=payload.wallet_number,
        amount=payload.amount,
        note=payload.note,
        pin=payload.pin,
    )
    body = {
        "message": "Transfer completed",
        "data": {
            "reference": txn.reference,
            "status": txn.status,
            "amount": txn.amount,
            "currency": txn.currency,
            "message": "Transfer completed",
        },
    }
    save_response(request, payload, endpoint, body)
    return body


@router.get(
    "/transfers/{reference}",
    response=ApiResponse[TransactionSchema],
    auth=jwt_or_api_key("read"),
)
def transfer_status(request: AuthenticatedRequest, reference: str):
    txn = WalletService.get_transaction(request.auth, reference)
    if txn.transaction_type not in {"transfer_out", "transfer_in"}:
        raise APIException("Transaction is not a transfer", 400)
    return {
        "message": "Transfer fetched",
        "data": serialize_transaction(txn),
    }


@router.post(
    "/paystack/webhook",
    response=WebhookResponseSchema,
    auth=None,
    summary="Paystack webhook",
)
@csrf_exempt
def paystack_webhook(request: HttpRequest):
    body = PaystackWebhookValidator.validate_signature(request)
    payload = json.loads(body)
    process_paystack_event(payload)
    return {"status": True}
