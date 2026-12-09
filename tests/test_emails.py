import pytest

from apps.accounts.models import User
from apps.core.email import EmailService
from apps.core.models import EmailLog


@pytest.mark.django_db
def test_all_email_templates_render_and_are_logged():
    user = User.objects.create_user(
        email="mail@example.com",
        password="CorrectHorseBatteryStaple1!",
        first_name="Ada",
    )

    assert EmailService.send_verification_email(user, "verify-token")
    assert EmailService.send_password_reset_email(user, "reset-token")
    assert EmailService.send_google_account_email(user)
    assert EmailService.send_welcome_email(user)
    assert EmailService.send_security_alert_email(
        user, "New device", "A new device signed in to your account."
    )
    assert EmailService.send_subscription_reminder_email(
        user,
        provider_name="Streamly",
        amount_minor=2_000,
        currency="NGN",
        due_date="2026-12-02",
        days_until_due=2,
        shortfall_minor=500,
    )
    assert EmailService.send_low_balance_email(
        user,
        required_minor=2_000,
        available_minor=1_500,
        currency="NGN",
    )
    assert EmailService.send_generic_email(
        user, title="Wallet update", content="Your wallet was updated."
    )

    logs = EmailLog.objects.filter(to_email=user.email)
    assert logs.count() == 8
    assert set(logs.values_list("template", flat=True)) == {
        "verification",
        "password_reset",
        "google_account",
        "welcome",
        "security_alert",
        "subscription_reminder",
        "low_balance",
        "generic",
    }
    assert not logs.exclude(status=EmailLog.Status.SENT).exists()
