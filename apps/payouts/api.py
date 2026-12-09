from uuid import UUID

from ninja import Router

from apps.core.auth import jwt_auth
from apps.core.idempotency import get_cached_response, save_response
from apps.core.pagination import paginate
from apps.core.ratelimit import rate_limit
from apps.core.types import AuthenticatedRequest
from apps.payouts.schemas import (
    AddBankAccountSchema,
    BankAccountSchema,
    BankSchema,
    ResolveAccountSchema,
    ResolvedAccountSchema,
    WithdrawalCreateSchema,
    WithdrawalSchema,
    WithdrawalStatusSchema,
)
from apps.payouts.serializers import serialize_bank_account, serialize_withdrawal
from apps.payouts.services import PayoutService
from config.schema import ApiResponse

router = Router(tags=["Payouts"])


@router.get("/banks", response=ApiResponse[list[BankSchema]], auth=jwt_auth)
def list_banks(request: AuthenticatedRequest):
    banks = PayoutService.list_banks()
    return {
        "message": "Banks fetched",
        "data": [
            {
                "name": bank.get("name", ""),
                "code": bank.get("code", ""),
                "currency": bank.get("currency", "NGN"),
            }
            for bank in banks
        ],
    }


@router.post(
    "/bank-accounts/resolve",
    response=ApiResponse[ResolvedAccountSchema],
    auth=jwt_auth,
)
def resolve_account(request: AuthenticatedRequest, payload: ResolveAccountSchema):
    resolved = PayoutService.resolve_account(
        payload.account_number, payload.bank_code
    )
    return {
        "message": "Account resolved",
        "data": {
            "account_name": resolved.get("account_name", ""),
            "account_number": resolved.get("account_number", payload.account_number),
            "bank_code": payload.bank_code,
        },
    }


@router.get(
    "/bank-accounts",
    response=ApiResponse[list[BankAccountSchema]],
    auth=jwt_auth,
)
def list_bank_accounts(request: AuthenticatedRequest):
    accounts = PayoutService.list_bank_accounts(request.auth)
    return {
        "message": "Bank accounts fetched",
        "data": [serialize_bank_account(account) for account in accounts],
    }


@router.post(
    "/bank-accounts",
    response=ApiResponse[BankAccountSchema],
    auth=jwt_auth,
)
@rate_limit(scope="bank-account-add", limit=10, window_seconds=3600)
def add_bank_account(request: AuthenticatedRequest, payload: AddBankAccountSchema):
    account = PayoutService.add_bank_account(
        request.auth,
        bank_code=payload.bank_code,
        account_number=payload.account_number,
        bank_name=payload.bank_name,
    )
    return {
        "message": "Bank account added",
        "data": serialize_bank_account(account),
    }


@router.delete(
    "/bank-accounts/{account_id}",
    response=ApiResponse[dict],
    auth=jwt_auth,
)
def delete_bank_account(request: AuthenticatedRequest, account_id: UUID):
    PayoutService.delete_bank_account(request.auth, account_id)
    return {"message": "Bank account removed", "data": {"id": account_id}}


@router.post(
    "/withdrawals",
    response=ApiResponse[WithdrawalSchema],
    auth=jwt_auth,
)
@rate_limit(scope="withdrawal", limit=10, window_seconds=3600)
def create_withdrawal(request: AuthenticatedRequest, payload: WithdrawalCreateSchema):
    endpoint = "payouts.withdrawals"
    cached = get_cached_response(request, payload, endpoint)
    if cached is not None:
        return cached

    withdrawal = PayoutService.initiate_withdrawal(
        request.auth,
        bank_account_id=payload.bank_account_id,
        amount=payload.amount,
        pin=payload.pin,
    )
    body = {
        "message": "Withdrawal submitted",
        "data": serialize_withdrawal(withdrawal),
    }
    save_response(request, payload, endpoint, body)
    return body


@router.get(
    "/withdrawals",
    response=ApiResponse[list[WithdrawalSchema]],
    auth=jwt_auth,
)
def list_withdrawals(request: AuthenticatedRequest):
    queryset = PayoutService.list_withdrawals(request.auth)
    items, meta = paginate(request, queryset)
    return {
        "message": "Withdrawals fetched",
        "data": [serialize_withdrawal(withdrawal) for withdrawal in items],
        "meta": meta,
    }


@router.get(
    "/withdrawals/{reference}",
    response=ApiResponse[WithdrawalStatusSchema],
    auth=jwt_auth,
)
def get_withdrawal(request: AuthenticatedRequest, reference: str):
    withdrawal = PayoutService.get_withdrawal(request.auth, reference)
    return {
        "message": "Withdrawal fetched",
        "data": {
            "reference": withdrawal.reference,
            "status": withdrawal.status,
            "amount": withdrawal.amount,
            "currency": withdrawal.currency,
            "failure_reason": withdrawal.failure_reason,
        },
    }
