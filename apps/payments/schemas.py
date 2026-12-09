from datetime import datetime
from decimal import Decimal
from uuid import UUID

from ninja import Schema
from pydantic import Field


class MerchantCreateSchema(Schema):
    business_name: str = Field(min_length=2, max_length=150)
    email: str = ""
    phone: str = ""


class MerchantUpdateSchema(Schema):
    business_name: str | None = Field(default=None, max_length=150)
    email: str | None = None
    phone: str | None = None
    logo_url: str | None = None


class MerchantSchema(Schema):
    id: UUID
    business_name: str
    slug: str
    email: str = ""
    phone: str = ""
    logo_url: str = ""
    status: str
    fee_percent: Decimal
    created_at: datetime


class PaymentLinkCreateSchema(Schema):
    amount: int = Field(gt=0, description="Amount in kobo")
    description: str = Field(default="", max_length=255)
    single_use: bool = True
    expires_at: datetime | None = None


class PaymentLinkSchema(Schema):
    reference: str
    amount: int
    currency: str
    description: str = ""
    status: str
    single_use: bool
    expires_at: datetime | None = None
    created_at: datetime


class PublicPaymentLinkSchema(Schema):
    reference: str
    amount: int
    currency: str
    description: str = ""
    merchant_name: str
    merchant_slug: str
    status: str
    expires_at: datetime | None = None


class PaymentIntentCreateSchema(Schema):
    payment_link_reference: str | None = None
    merchant_slug: str | None = None
    amount: int | None = Field(default=None, gt=0)
    description: str = Field(default="", max_length=255)


class PaymentIntentConfirmSchema(Schema):
    pin: str | None = Field(default=None, min_length=4, max_length=6)


class PaymentIntentSchema(Schema):
    reference: str
    amount: int
    fee: int
    currency: str
    status: str
    merchant_name: str
    description: str = ""
    created_at: datetime
    paid_at: datetime | None = None


class RefundCreateSchema(Schema):
    amount: int | None = Field(default=None, gt=0)
    reason: str = Field(default="", max_length=255)


class RefundSchema(Schema):
    reference: str
    amount: int
    currency: str
    status: str
    reason: str = ""
    created_at: datetime


class BillerSchema(Schema):
    name: str
    slug: str
    category: str
    logo_url: str = ""


class BillPaySchema(Schema):
    biller_slug: str
    amount: int = Field(gt=0)
    pin: str | None = Field(default=None, min_length=4, max_length=6)
    metadata: dict = Field(default_factory=dict)


class BillPaymentSchema(Schema):
    reference: str
    biller_name: str
    amount: int
    currency: str
    status: str
    created_at: datetime
