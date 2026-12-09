import hashlib
import json
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.core.exceptions import Conflict
from apps.core.models import IdempotencyKey
from apps.core.types import AuthenticatedRequest


def request_hash(payload: Any) -> str:
    if hasattr(payload, "model_dump"):
        raw = json.dumps(payload.model_dump(mode="json"), sort_keys=True, default=str)
    else:
        raw = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached_response(
    request: AuthenticatedRequest, payload: Any, endpoint: str
) -> dict[str, Any] | None:
    key = request.headers.get("Idempotency-Key")
    if not key:
        return None

    existing = IdempotencyKey.objects.filter(user=request.auth, key=key, endpoint=endpoint).first()
    if existing is None:
        return None
    if existing.expires_at <= timezone.now():
        existing.delete()
        return None

    if existing.request_hash != request_hash(payload):
        raise Conflict("This Idempotency-Key was already used with a different request body")
    return existing.response_body


def save_response(
    request: AuthenticatedRequest, payload: Any, endpoint: str, response_body: dict[str, Any]
) -> None:
    key = request.headers.get("Idempotency-Key")
    if not key:
        return

    IdempotencyKey.objects.update_or_create(
        user=request.auth,
        key=key,
        endpoint=endpoint,
        defaults={
            "request_hash": request_hash(payload),
            "response_status": 200,
            "response_body": json.loads(json.dumps(response_body, cls=DjangoJSONEncoder)),
            "expires_at": timezone.now() + timedelta(hours=settings.IDEMPOTENCY_TTL_HOURS),
        },
    )
