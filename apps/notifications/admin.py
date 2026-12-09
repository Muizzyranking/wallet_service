from django.contrib import admin

from .models import Notification, NotificationPreference


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "notification_type",
        "title",
        "channel",
        "status",
        "read_at",
        "created_at",
    )
    list_filter = ("notification_type", "channel", "status")
    search_fields = ("user__email", "title", "body")
    readonly_fields = ("created_at",)


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "email_enabled",
        "sms_enabled",
        "push_enabled",
        "subscription_reminders",
        "transaction_alerts",
        "security_alerts",
    )
    search_fields = ("user__email",)
