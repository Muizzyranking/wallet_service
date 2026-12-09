from typing import Any

from apps.notifications.models import Notification, NotificationPreference


def serialize_notification(notification: Notification) -> dict[str, Any]:
    return {
        "id": notification.pk,
        "notification_type": notification.notification_type,
        "title": notification.title,
        "body": notification.body,
        "data": notification.data,
        "read_at": notification.read_at,
        "created_at": notification.created_at,
    }


def serialize_preferences(preferences: NotificationPreference) -> dict[str, Any]:
    return {
        "email_enabled": preferences.email_enabled,
        "sms_enabled": preferences.sms_enabled,
        "push_enabled": preferences.push_enabled,
        "subscription_reminders": preferences.subscription_reminders,
        "transaction_alerts": preferences.transaction_alerts,
        "security_alerts": preferences.security_alerts,
    }
