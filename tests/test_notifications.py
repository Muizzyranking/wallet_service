import pytest
from django.test import Client

from apps.accounts.models import User
from apps.notifications.services import NotificationService

from .helpers import auth, patch_json, post_json


@pytest.mark.django_db
def test_notification_list_read_and_preferences():
    user = User.objects.create_user(
        email="notify@example.com", password="CorrectHorseBatteryStaple1!"
    )
    notification = NotificationService.notify(
        user,
        notification_type="transfer_in",
        title="Money received",
        body="You received NGN 1,000.00",
        data={"reference": "TRF-TEST"},
    )

    client = Client()
    listed = client.get("/api/notifications", **auth(user))
    assert listed.status_code == 200, listed.content
    body = listed.json()
    assert body["data"][0]["id"] == str(notification.pk)
    assert body["data"][0]["read_at"] is None

    read = post_json(
        client,
        f"/api/notifications/{notification.pk}/read",
        {},
        **auth(user),
    )
    assert read.status_code == 200, read.content
    assert read.json()["data"]["read_at"] is not None

    preferences = client.get("/api/notifications/preferences", **auth(user))
    assert preferences.status_code == 200, preferences.content
    assert preferences.json()["data"]["email_enabled"] is True

    updated = patch_json(
        client,
        "/api/notifications/preferences",
        {"email_enabled": False, "subscription_reminders": False},
        **auth(user),
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["data"]["email_enabled"] is False
    assert updated.json()["data"]["subscription_reminders"] is False
