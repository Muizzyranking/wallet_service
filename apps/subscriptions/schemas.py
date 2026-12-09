from datetime import date, datetime
from uuid import UUID

from ninja import Schema
from pydantic import Field


class ProviderSchema(Schema):
    name: str
    slug: str
    category: str = ""
    logo_url: str = ""
    website: str = ""


class SubscriptionCreateSchema(Schema):
    provider_slug: str
    plan_name: str = Field(default="", max_length=150)
    amount: int = Field(gt=0, description="Amount in kobo")
    cycle: str = "monthly"
    next_due_date: date
    reminder_days: list[int] = Field(default_factory=lambda: [7, 3, 1])
    auto_reserve: bool = True
    reserve_days_before: int = Field(default=3, ge=0, le=30)


class SubscriptionUpdateSchema(Schema):
    plan_name: str | None = None
    amount: int | None = Field(default=None, gt=0)
    cycle: str | None = None
    next_due_date: date | None = None
    reminder_days: list[int] | None = None
    auto_reserve: bool | None = None
    reserve_days_before: int | None = Field(default=None, ge=0, le=30)
    status: str | None = None


class SubscriptionSchema(Schema):
    id: UUID
    provider_name: str
    provider_slug: str
    plan_name: str = ""
    amount: int
    currency: str
    cycle: str
    next_due_date: date
    reminder_days: list[int]
    auto_reserve: bool
    status: str
    created_at: datetime


class SubscriptionSummarySchema(Schema):
    currency: str
    monthly_total: int
    upcoming_total: int
    available_balance: int
    shortfall: int
    count: int


class MarkPaidSchema(Schema):
    paid_from_wallet: bool = False
    pin: str | None = Field(default=None, min_length=4, max_length=6)


class SubscriptionChargeSchema(Schema):
    reference: str
    amount: int
    currency: str
    status: str
    paid_from_wallet: bool
    created_at: datetime
