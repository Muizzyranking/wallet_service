from datetime import datetime
from uuid import UUID

from ninja import Schema


class NotificationSchema(Schema):
    id: UUID
    notification_type: str
    title: str
    body: str
    data: dict
    read_at: datetime | None = None
    created_at: datetime


class NotificationPreferenceSchema(Schema):
    email_enabled: bool
    sms_enabled: bool
    push_enabled: bool
    subscription_reminders: bool
    transaction_alerts: bool
    security_alerts: bool


class NotificationPreferenceUpdateSchema(Schema):
    email_enabled: bool | None = None
    sms_enabled: bool | None = None
    push_enabled: bool | None = None
    subscription_reminders: bool | None = None
    transaction_alerts: bool | None = None
    security_alerts: bool | None = None
