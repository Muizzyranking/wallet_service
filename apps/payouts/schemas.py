from datetime import datetime
from uuid import UUID

from ninja import Schema
from pydantic import Field


class BankSchema(Schema):
    name: str
    code: str
    currency: str = "NGN"


class BankAccountSchema(Schema):
    id: UUID
    bank_name: str
    bank_code: str
    account_number: str
    account_name: str
    currency: str
    is_default: bool
    is_verified: bool


class AddBankAccountSchema(Schema):
    bank_code: str = Field(min_length=1, max_length=20)
    account_number: str = Field(min_length=6, max_length=32)
    bank_name: str = Field(default="", max_length=150)


class ResolveAccountSchema(Schema):
    account_number: str = Field(min_length=6, max_length=32)
    bank_code: str = Field(min_length=1, max_length=20)


class ResolvedAccountSchema(Schema):
    account_name: str
    account_number: str
    bank_code: str


class WithdrawalCreateSchema(Schema):
    bank_account_id: UUID
    amount: int = Field(gt=0, description="Amount in kobo")
    pin: str | None = Field(default=None, min_length=4, max_length=6)


class WithdrawalSchema(Schema):
    reference: str
    amount: int
    fee: int
    currency: str
    status: str
    bank_account_id: UUID
    failure_reason: str = ""
    created_at: datetime


class WithdrawalStatusSchema(Schema):
    reference: str
    status: str
    amount: int
    currency: str
    failure_reason: str = ""
