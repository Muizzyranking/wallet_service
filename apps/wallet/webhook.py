import hashlib
import hmac
import json
import logging
from typing import Any

from django.conf import settings
from django.http import HttpRequest
from django.utils import timezone

from apps.core.exceptions import APIException
from apps.wallet.models import WebhookEvent
from apps.wallet.services import WalletService

logger = logging.getLogger(__name__)


class PaystackWebhookValidator:
    @staticmethod
    def validate_signature(request: HttpRequest) -> bytes:
        signature = request.headers.get("x-paystack-signature")
        if not signature:
            raise APIException("Missing webhook signature", 400)

        body = request.body
        secret_key = settings.PAYSTACK_SECRET_KEY
        if not secret_key:
            raise APIException("Paystack is not configured", 503)
        secret = secret_key.encode("utf-8")
        expected = hmac.new(secret, body, hashlib.sha512).hexdigest()

        if not hmac.compare_digest(signature, expected):
            raise APIException("Invalid webhook signature", 400)

        return body


def process_paystack_event(payload: dict[str, Any]) -> WebhookEvent:
    event_type = payload.get("event", "")
    data = payload.get("data", {}) or {}
    event_id = str(
        data.get("id")
        or data.get("reference")
        or hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    )

    event, created = WebhookEvent.objects.get_or_create(
        provider="paystack",
        event_id=event_id,
        defaults={
            "event_type": event_type,
            "payload": payload,
            "signature_valid": True,
        },
    )
    if not created and event.processed_at is not None:
        logger.info("Ignoring duplicate webhook event %s", event_id)
        return event

    try:
        if event_type == "charge.success":
            reference = data.get("reference")
            if reference and data.get("status") == "success":
                WalletService.process_deposit(reference, data)

        elif event_type in {"transfer.success", "transfer.failed", "transfer.reversed"}:
            from apps.payouts.services import PayoutService

            PayoutService.process_transfer_webhook(event_type, data)

        elif event_type in {"refund.processed", "refund.failed"}:
            from apps.payments.services import PaymentService

            PaymentService.process_refund_webhook(event_type, data)

        event.processed_at = timezone.now()
        event.error = ""
        event.save(update_fields=["processed_at", "error"])
    except Exception as exc:
        logger.exception("Paystack webhook processing failed: %s", event_id)
        event.error = str(exc)[:4000]
        event.save(update_fields=["error"])
        raise

    return event
