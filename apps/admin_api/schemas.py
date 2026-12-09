from datetime import datetime
from uuid import UUID

from ninja import Schema
from pydantic import Field


class AdminOverviewSchema(Schema):
    users_total: int
    users_active: int
    wallets_total: int
    total_balance: int
    total_held: int
    transactions_today: int
    turnover_today: int
    deposits_today: int
    withdrawals_today: int
    pending_withdrawals: int
    merchants_total: int
    active_subscriptions: int
    unread_notifications: int


class AdminUserSchema(Schema):
    id: int
    email: str
    first_name: str = ""
    last_name: str = ""
    phone: str = ""
    wallet_number: str | None = None
    email_verified: bool = False
    kyc_tier: int = 0
    is_active: bool
    is_staff: bool
    is_superuser: bool
    balance: int = 0
    held: int = 0
    created_at: datetime


class AdminUserUpdateSchema(Schema):
    is_active: bool | None = None
    is_staff: bool | None = None
    kyc_tier: int | None = Field(default=None, ge=0, le=3)


class AdminTransactionSchema(Schema):
    id: UUID
    reference: str
    user_id: int
    user_email: str
    transaction_type: str
    direction: str
    amount: int
    currency: str
    status: str
    balance_after: int | None = None
    description: str = ""
    created_at: datetime


class AdminWithdrawalSchema(Schema):
    reference: str
    user_id: int
    user_email: str
    amount: int
    fee: int
    currency: str
    status: str
    bank_account_id: UUID
    bank_name: str
    failure_reason: str = ""
    created_at: datetime


class AdminReconciliationItemSchema(Schema):
    wallet_id: UUID
    user_id: int
    user_email: str
    currency: str
    cached_balance: int
    ledger_balance: int
    difference: int
    matches: bool


class AdminReconciliationSchema(Schema):
    checked: int
    mismatched: int
    items: list[AdminReconciliationItemSchema]


class AdminUserDetailSchema(Schema):
    user: AdminUserSchema
    recent_transactions: list[AdminTransactionSchema]
