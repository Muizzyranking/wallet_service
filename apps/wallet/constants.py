from decimal import Decimal

from django.conf import settings

from apps.core.exceptions import APIException
from apps.wallet.models import Currency

CURRENCY_MINOR_UNITS: dict[str, int] = {
    Currency.NGN: 100,
}


def supported_currencies() -> list[str]:
    return [currency for currency in settings.SUPPORTED_CURRENCIES if currency in Currency.values]


def validate_currency(currency: str | None = None) -> str:
    currency = (currency or settings.DEFAULT_CURRENCY).upper()
    if currency not in Currency.values:
        raise APIException(f"Unsupported currency: {currency}", 400)
    if currency not in supported_currencies():
        raise APIException(f"Currency is not enabled: {currency}", 400)
    return currency


def validate_amount(
    amount: int,
    currency: str,
    *,
    min_setting: int,
    max_setting: int,
    label: str = "amount",
) -> int:
    currency = validate_currency(currency)
    if not isinstance(amount, int):
        raise APIException(f"{label} must be an integer in minor units", 400)
    if amount <= 0:
        raise APIException(f"{label} must be greater than zero", 400)
    if amount < min_setting:
        raise APIException(
            f"Minimum {label} is {min_setting} minor units ({currency})", 400
        )
    if amount > max_setting:
        raise APIException(
            f"Maximum {label} is {max_setting} minor units ({currency})", 400
        )
    return amount


def validate_deposit_amount(amount: int, currency: str = Currency.NGN) -> int:
    return validate_amount(
        amount,
        currency,
        min_setting=settings.MIN_DEPOSIT_MINOR,
        max_setting=settings.MAX_DEPOSIT_MINOR,
        label="deposit amount",
    )


def validate_transfer_amount(amount: int, currency: str = Currency.NGN) -> int:
    return validate_amount(
        amount,
        currency,
        min_setting=settings.MIN_TRANSFER_MINOR,
        max_setting=settings.MAX_TRANSFER_MINOR,
        label="transfer amount",
    )


def validate_withdrawal_amount(amount: int, currency: str = Currency.NGN) -> int:
    return validate_amount(
        amount,
        currency,
        min_setting=settings.MIN_WITHDRAWAL_MINOR,
        max_setting=settings.MAX_WITHDRAWAL_MINOR,
        label="withdrawal amount",
    )


def format_minor(amount: int, currency: str = Currency.NGN) -> str:
    unit = CURRENCY_MINOR_UNITS.get(currency, 100)
    value = Decimal(amount) / Decimal(unit)
    return f"{currency} {value:,.2f}"
