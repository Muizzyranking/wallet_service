import pytest
from django.test import Client

from apps.accounts.models import User

from .helpers import auth


@pytest.mark.django_db
def test_admin_api_requires_staff_user():
    user = User.objects.create_user(
        email="member@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    response = client.get("/api/admin/overview", **auth(user))
    assert response.status_code == 403
    assert response.json()["message"]


@pytest.mark.django_db
def test_admin_can_read_overview_and_update_user():
    staff = User.objects.create_user(
        email="staff@example.com",
        password="CorrectHorseBatteryStaple1!",
        is_staff=True,
    )
    member = User.objects.create_user(
        email="member@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    overview = client.get("/api/admin/overview", **auth(staff))
    assert overview.status_code == 200
    assert overview.json()["data"]["users_total"] == 2

    users = client.get("/api/admin/users", **auth(staff))
    assert users.status_code == 200
    assert len(users.json()["data"]) == 2

    updated = client.patch(
        f"/api/admin/users/{member.pk}",
        data='{"kyc_tier": 1, "is_staff": true}',
        content_type="application/json",
        **auth(staff),
    )
    assert updated.status_code == 200, updated.content
    assert updated.json()["data"]["kyc_tier"] == 1
    assert updated.json()["data"]["is_staff"] is True
