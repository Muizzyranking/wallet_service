import json

import pytest
from django.test import Client
from ninja_jwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.core.models import EmailLog

from .helpers import auth


def post_json(client: Client, path: str, payload: dict, **headers):
    return client.post(
        path,
        data=json.dumps(payload),
        content_type="application/json",
        **headers,
    )


@pytest.mark.django_db
def test_register_login_and_me_envelope():
    client = Client()

    response = post_json(
        client,
        "/api/auth/register",
        {
            "email": "ada@example.com",
            "password": "CorrectHorseBatteryStaple1!",
            "first_name": "Ada",
            "last_name": "Lovelace",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["message"]
    assert body["errors"] is None
    assert body["data"]["access"]
    assert body["data"]["refresh"]
    assert body["data"]["user"]["email"] == "ada@example.com"
    assert len(body["data"]["user"]["wallet_number"]) == 13
    assert EmailLog.objects.filter(to_email="ada@example.com").exists()

    login = post_json(
        client,
        "/api/auth/login",
        {"email": "ada@example.com", "password": "CorrectHorseBatteryStaple1!"},
    )
    assert login.status_code == 200
    access = login.json()["data"]["access"]

    me = client.get("/api/auth/me", HTTP_AUTHORIZATION=f"Bearer {access}")
    assert me.status_code == 200
    me_body = me.json()
    assert me_body["data"]["user"]["email"] == "ada@example.com"
    assert me_body["data"]["wallets"][0]["currency"] == "NGN"

    wallets = client.get("/api/wallet/", HTTP_AUTHORIZATION=f"Bearer {access}")
    assert wallets.status_code == 200
    assert wallets.json()["data"][0]["balance"] == 0


@pytest.mark.django_db
def test_validation_errors_use_standard_envelope():
    client = Client()
    response = post_json(
        client,
        "/api/auth/register",
        {"email": "not-an-email", "password": "short"},
    )
    assert response.status_code == 422
    body = response.json()
    assert body["message"] == "Validation failed"
    assert body["data"] is None
    assert isinstance(body["errors"], list)
    assert body["errors"]
    assert any(error["field"] == "email" for error in body["errors"])


@pytest.mark.django_db
def test_unknown_route_uses_standard_envelope():
    client = Client()
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["message"]
    assert body["data"] is None


@pytest.mark.django_db
def test_google_only_account_cannot_use_password_reset():
    user = User.objects.create_user(
        email="google@example.com", password=None, first_name="Grace"
    )
    client = Client()

    login = post_json(
        client,
        "/api/auth/login",
        {"email": user.email, "password": "anything"},
    )
    assert login.status_code == 400
    assert "Google" in login.json()["message"]

    forgot = post_json(
        client,
        "/api/auth/password/forgot",
        {"email": user.email},
    )
    assert forgot.status_code == 200
    assert EmailLog.objects.filter(
        to_email=user.email, template="google_account"
    ).exists()


@pytest.mark.django_db
def test_refresh_and_logout():
    user = User.objects.create_user(
        email="refresh@example.com", password="CorrectHorseBatteryStaple1!"
    )
    refresh = str(RefreshToken.for_user(user))
    client = Client()

    refreshed = post_json(client, "/api/auth/refresh", {"refresh": refresh})
    assert refreshed.status_code == 200
    new_refresh = refreshed.json()["data"]["refresh"]
    assert new_refresh

    logout = post_json(client, "/api/auth/logout", {"refresh": new_refresh})
    assert logout.status_code == 200


@pytest.mark.django_db
def test_avatar_upload_and_gravatar_fallback():
    import hashlib
    import io

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    user = User.objects.create_user(
        email="avatar@example.com", password="CorrectHorseBatteryStaple1!"
    )
    client = Client()

    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, format="PNG")
    upload = SimpleUploadedFile(
        "avatar.png", buffer.getvalue(), content_type="image/png"
    )

    uploaded = client.post(
        "/api/auth/avatar",
        data={"avatar": upload},
        **auth(user),
    )
    assert uploaded.status_code == 200, uploaded.content
    assert "/media/avatars/" in uploaded.json()["data"]["profile_picture"]

    removed = client.delete("/api/auth/avatar", **auth(user))
    assert removed.status_code == 200
    digest = hashlib.md5(user.email.encode("utf-8")).hexdigest()
    assert digest in removed.json()["data"]["profile_picture"]
