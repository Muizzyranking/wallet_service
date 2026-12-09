from ninja import Router

from apps.admin_api.auth import admin_auth
from apps.admin_api.schemas import (
    AdminOverviewSchema,
    AdminReconciliationSchema,
    AdminTransactionSchema,
    AdminUserDetailSchema,
    AdminUserSchema,
    AdminUserUpdateSchema,
    AdminWithdrawalSchema,
)
from apps.admin_api.serializers import (
    serialize_admin_transaction,
    serialize_admin_user,
    serialize_admin_withdrawal,
)
from apps.admin_api.services import AdminService
from apps.core.pagination import paginate
from apps.core.types import AdminRequest
from config.schema import ApiResponse

router = Router(tags=["Admin"], auth=admin_auth)


@router.get("/overview", response=ApiResponse[AdminOverviewSchema])
def overview(request: AdminRequest):
    return {"message": "Admin overview fetched", "data": AdminService.overview()}


@router.get("/users", response=ApiResponse[list[AdminUserSchema]])
def list_users(
    request: AdminRequest,
    search: str = "",
    is_active: bool | None = None,
    email_verified: bool | None = None,
):
    queryset = AdminService.list_users(
        search=search,
        is_active=is_active,
        email_verified=email_verified,
    )
    items, meta = paginate(request, queryset)
    return {
        "message": "Users fetched",
        "data": [serialize_admin_user(user) for user in items],
        "meta": meta,
    }


@router.get("/users/{user_id}", response=ApiResponse[AdminUserDetailSchema])
def get_user(request: AdminRequest, user_id: int):
    user = AdminService.get_user(user_id)
    recent = AdminService.list_transactions(user_id=user_id)[:10]
    return {
        "message": "User fetched",
        "data": {
            "user": serialize_admin_user(user),
            "recent_transactions": [
                serialize_admin_transaction(txn) for txn in recent
            ],
        },
    }


@router.patch("/users/{user_id}", response=ApiResponse[AdminUserSchema])
def update_user(
    request: AdminRequest,
    user_id: int,
    payload: AdminUserUpdateSchema,
):
    user = AdminService.update_user(
        user_id, **payload.model_dump(exclude_none=True)
    )
    return {"message": "User updated", "data": serialize_admin_user(user)}


@router.get(
    "/transactions", response=ApiResponse[list[AdminTransactionSchema]]
)
def list_transactions(
    request: AdminRequest,
    user_id: int | None = None,
    status: str | None = None,
    transaction_type: str | None = None,
    reference: str = "",
):
    queryset = AdminService.list_transactions(
        user_id=user_id,
        status=status,
        transaction_type=transaction_type,
        reference=reference,
    )
    items, meta = paginate(request, queryset)
    return {
        "message": "Transactions fetched",
        "data": [serialize_admin_transaction(txn) for txn in items],
        "meta": meta,
    }


@router.get(
    "/transactions/{reference}",
    response=ApiResponse[AdminTransactionSchema],
)
def get_transaction(request: AdminRequest, reference: str):
    txn = AdminService.get_transaction(reference)
    return {"message": "Transaction fetched", "data": serialize_admin_transaction(txn)}


@router.get("/withdrawals", response=ApiResponse[list[AdminWithdrawalSchema]])
def list_withdrawals(
    request: AdminRequest,
    user_id: int | None = None,
    status: str | None = None,
):
    queryset = AdminService.list_withdrawals(user_id=user_id, status=status)
    items, meta = paginate(request, queryset)
    return {
        "message": "Withdrawals fetched",
        "data": [serialize_admin_withdrawal(item) for item in items],
        "meta": meta,
    }


@router.get(
    "/withdrawals/{reference}",
    response=ApiResponse[AdminWithdrawalSchema],
)
def get_withdrawal(request: AdminRequest, reference: str):
    withdrawal = AdminService.get_withdrawal(reference)
    return {
        "message": "Withdrawal fetched",
        "data": serialize_admin_withdrawal(withdrawal),
    }


@router.get("/reconciliation", response=ApiResponse[AdminReconciliationSchema])
def reconciliation(request: AdminRequest, limit: int = 500):
    return {
        "message": "Reconciliation fetched",
        "data": AdminService.reconcile(limit=limit),
    }
