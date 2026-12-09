from datetime import datetime
from uuid import UUID

from ninja import Schema
from pydantic import Field


class WalletSchema(Schema):
    id: UUID
    currency: str
    balance: int
    available_balance: int
    held: int


class DepositSchema(Schema):
    amount: int = Field(gt=0, description="Amount in kobo")
    callback_url: str | None = None


class DepositResponseSchema(Schema):
    reference: str
    authorization_url: str
    amount: int
    currency: str
    status: str


class DepositStatusSchema(Schema):
    reference: str
    status: str
    amount: int
    currency: str


class TransferSchema(Schema):
    wallet_number: str = Field(min_length=13, max_length=13)
    amount: int = Field(gt=0, description="Amount in kobo")
    note: str = Field(default="", max_length=255)
    pin: str | None = Field(default=None, min_length=4, max_length=6)


class TransferResponseSchema(Schema):
    reference: str
    status: str
    amount: int
    currency: str
    message: str


class TransactionSchema(Schema):
    id: UUID
    reference: str
    transaction_type: str
    direction: str
    amount: int
    currency: str
    status: str
    balance_after: int | None = None
    counterparty_wallet_number: str | None = None
    description: str = ""
    created_at: datetime


class WebhookResponseSchema(Schema):
    status: bool
