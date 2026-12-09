import logging
from typing import Any

import httpx
from django.conf import settings

from apps.core.exceptions import APIException

logger = logging.getLogger(__name__)


class PaystackService:
    """Thin synchronous client for the Paystack API.

    Keeping provider calls synchronous makes money movements easier to reason
    about: the ledger transaction and the provider call happen in one request
    path, and background jobs handle retries.
    """

    def __init__(self) -> None:
        self.secret_key = settings.PAYSTACK_SECRET_KEY
        self.base_url = settings.PAYSTACK_BASE_URL.rstrip("/")
        self.headers = {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self.secret_key:
            raise APIException("Paystack is not configured", 503)

        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=20) as client:
                response = client.request(
                    method, url, json=json, params=params, headers=self.headers
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            message = "Paystack request failed"
            try:
                message = exc.response.json().get("message", message)
            except Exception:  # noqa: BLE001
                pass
            logger.warning("Paystack %s %s failed: %s", method, path, message)
            raise APIException(message, 400) from exc
        except httpx.HTTPError as exc:
            logger.warning("Paystack network error: %s", exc)
            raise APIException("Could not reach Paystack. Please try again.", 502) from exc

        if not data.get("status"):
            raise APIException(data.get("message", "Paystack request failed"), 400)
        return data.get("data", {})

    def initialize_transaction(
        self,
        *,
        email: str,
        amount: int,
        reference: str,
        currency: str = "NGN",
        callback_url: str | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "email": email,
            "amount": amount,
            "currency": currency,
            "reference": reference,
        }
        if callback_url:
            payload["callback_url"] = callback_url
        return self._request("POST", "/transaction/initialize", json=payload)

    def verify_transaction(self, reference: str) -> dict[str, Any]:
        return self._request("GET", f"/transaction/verify/{reference}")

    def resolve_account(self, account_number: str, bank_code: str) -> dict[str, Any]:
        return self._request(
            "GET",
            "/bank/resolve",
            params={"account_number": account_number, "bank_code": bank_code},
        )

    def list_banks(self, currency: str = "NGN") -> list[dict[str, Any]]:
        data = self._request("GET", "/bank", params={"currency": currency})
        return data if isinstance(data, list) else []

    def create_transfer_recipient(
        self,
        *,
        name: str,
        account_number: str,
        bank_code: str,
        currency: str = "NGN",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/transferrecipient",
            json={
                "type": "nuban",
                "name": name,
                "account_number": account_number,
                "bank_code": bank_code,
                "currency": currency,
            },
        )

    def initiate_transfer(
        self,
        *,
        amount: int,
        recipient_code: str,
        reference: str,
        reason: str = "Wallet withdrawal",
        currency: str = "NGN",
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/transfer",
            json={
                "source": "balance",
                "amount": amount,
                "recipient": recipient_code,
                "reason": reason,
                "reference": reference,
                "currency": currency,
            },
        )

    @staticmethod
    def convert_to_minor(amount: float) -> int:
        return int(round(amount * 100))

    @staticmethod
    def convert_from_minor(amount: int) -> float:
        return amount / 100
