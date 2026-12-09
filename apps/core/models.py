import uuid

from django.conf import settings
from django.db import models


class BaseModel(models.Model):
    """
    Abstract base for models identified by a UUID.

    ``created_at`` is provided here because every model has it. Models that
    need ``updated_at`` declare it explicitly.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        abstract = True


class EmailLog(BaseModel):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    to_email = models.EmailField(db_index=True)
    subject = models.CharField(max_length=255)
    template = models.CharField(max_length=100, blank=True)
    provider = models.CharField(max_length=50, default="stub")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True
    )
    error = models.TextField(blank=True)

    class Meta:
        db_table = "email_logs"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.to_email} - {self.subject} ({self.status})"


class IdempotencyKey(BaseModel):
    """Stores the result of an idempotent request so retries are safe."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="idempotency_keys",
    )
    key = models.CharField(max_length=128, db_index=True)
    endpoint = models.CharField(max_length=255)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(default=200)
    response_body = models.JSONField(default=dict)
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "idempotency_keys"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "key", "endpoint"],
                name="unique_idempotency_key_per_user_endpoint",
            )
        ]

    def __str__(self) -> str:
        return f"{self.endpoint}:{self.key}"
