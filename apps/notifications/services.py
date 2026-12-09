import logging
from typing import Any
from uuid import UUID

from apps.core.email import EmailService
from apps.core.exceptions import NotFound

from .models import (
    Notification,
    NotificationChannel,
    NotificationPreference,
    NotificationStatus,
)

logger = logging.getLogger(__name__)


class NotificationService:
    @staticmethod
    def get_preferences(user) -> NotificationPreference:
        preferences, _ = NotificationPreference.objects.get_or_create(user=user)
        return preferences

    @staticmethod
    def _email_allowed(preferences: NotificationPreference, notification_type: str) -> bool:
        if not preferences.email_enabled:
            return False
        if notification_type in {"subscription_reminder", "low_balance"}:
            return preferences.subscription_reminders
        if notification_type in {"security_alert", "password_changed"}:
            return preferences.security_alerts
        return preferences.transaction_alerts

    @staticmethod
    def notify(
        user,
        *,
        notification_type: str,
        title: str,
        body: str,
        data: dict[str, Any] | None = None,
        send_email: bool = True,
    ) -> Notification:
        notification = Notification.objects.create(
            user=user,
            notification_type=notification_type,
            title=title,
            body=body,
            data=data or {},
            channel=NotificationChannel.IN_APP,
            status=NotificationStatus.SENT,
        )

        preferences = NotificationService.get_preferences(user)
        if send_email and NotificationService._email_allowed(
            preferences, notification_type
        ):
            EmailService.send_generic_email(
                user,
                title=title,
                content=body,
                subject=title,
            )

        return notification

    @staticmethod
    def list_notifications(user, unread_only: bool = False):
        queryset = Notification.objects.filter(user=user)
        if unread_only:
            queryset = queryset.filter(read_at__isnull=True)
        return queryset.order_by("-created_at")

    @staticmethod
    def mark_read(user, notification_id: UUID) -> Notification:
        notification = Notification.objects.filter(
            user=user, id=notification_id
        ).first()
        if notification is None:
            raise NotFound("Notification not found")
        if notification.read_at is None:
            from django.utils import timezone

            notification.read_at = timezone.now()
            notification.status = NotificationStatus.READ
            notification.save(update_fields=["read_at", "status"])
        return notification

    @staticmethod
    def mark_all_read(user) -> int:
        from django.utils import timezone

        return Notification.objects.filter(
            user=user, read_at__isnull=True
        ).update(read_at=timezone.now(), status=NotificationStatus.READ)

    @staticmethod
    def update_preferences(user, **fields) -> NotificationPreference:
        preferences = NotificationService.get_preferences(user)
        allowed = {
            "email_enabled",
            "sms_enabled",
            "push_enabled",
            "subscription_reminders",
            "transaction_alerts",
            "security_alerts",
        }
        for key, value in fields.items():
            if key in allowed and value is not None:
                setattr(preferences, key, value)
        preferences.save()
        return preferences
