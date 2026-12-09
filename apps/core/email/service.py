import logging
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.template import TemplateDoesNotExist
from django.template.loader import render_to_string
from django.utils import timezone

from apps.core.email.providers import get_email_provider
from apps.core.models import EmailLog

logger = logging.getLogger(__name__)


def _render_first(candidates: list[str], context: dict[str, Any]) -> str | None:
    for name in candidates:
        try:
            return render_to_string(name, context)
        except TemplateDoesNotExist:
            continue
    return None


def _display_name(user: Any) -> str:
    first_name = getattr(user, "first_name", "") or ""
    if first_name:
        return first_name
    return getattr(user, "email", "there")


def _format_minor(amount: int, currency: str) -> str:
    return f"{currency} {Decimal(amount) / Decimal(100):,.2f}"


class EmailService:
    """
    Renders templates and sends them through the configured provider.

    Template convention:
      templates/emails/<type>/body.html
      templates/emails/<type>/body.txt
      templates/emails/<type>/subject.txt   (optional)

    Any missing type-specific template falls back to ``generic``.
    """

    @staticmethod
    def build_context(**extra: Any) -> dict[str, Any]:
        context = {
            "brand_name": settings.PROJECT_NAME,
            "brand_url": settings.FRONTEND_URL,
            "support_email": settings.SUPPORT_EMAIL,
            "year": timezone.now().year,
            "preheader": "",
            "title": "",
            "content": "",
            "user_name": "there",
            "cta_url": "",
            "cta_label": "Continue",
        }
        context.update(extra)
        return context

    @classmethod
    def send(
        cls,
        email_type: str,
        to: str,
        context: dict[str, Any] | None = None,
        *,
        subject: str | None = None,
    ) -> bool:
        context = cls.build_context(**(context or {}))
        html = _render_first(
            [f"emails/{email_type}/body.html", "emails/generic/body.html"], context
        )
        text = _render_first([f"emails/{email_type}/body.txt", "emails/generic/body.txt"], context)

        if html is None:
            logger.error("No HTML email template found for type=%s", email_type)
            return False
        if text is None:
            text = context.get("content", "")

        resolved_subject = subject
        if not resolved_subject:
            rendered_subject = _render_first([f"emails/{email_type}/subject.txt"], context)
            resolved_subject = (
                (rendered_subject or "").strip()
                or context.get("title")
                or f"Notification from {settings.PROJECT_NAME}"
            )

        provider = get_email_provider()
        try:
            provider.send(
                to=to,
                subject=resolved_subject,
                html=html,
                text=text,
                template=email_type,
            )
            return True
        except Exception as exc:
            logger.exception("Failed to send %s email to %s", email_type, to)
            EmailLog.objects.create(
                to_email=to,
                subject=resolved_subject,
                template=email_type,
                provider=provider.name,
                status=EmailLog.Status.FAILED,
                error=str(exc)[:2000],
            )
            return False

    @classmethod
    def send_verification_email(cls, user: Any, token: str) -> bool:
        url = f"{settings.FRONTEND_URL.rstrip('/')}/verify-email?token={token}"
        return cls.send(
            "verification",
            user.email,
            {
                "user_name": _display_name(user),
                "title": "Verify your email address",
                "verification_url": url,
                "expires_in_hours": 24,
                "preheader": f"Verify your {settings.PROJECT_NAME} email address.",
            },
            subject=f"Verify your {settings.PROJECT_NAME} email",
        )

    @classmethod
    def send_password_reset_email(cls, user: Any, token: str) -> bool:
        url = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={token}"
        return cls.send(
            "password_reset",
            user.email,
            {
                "user_name": _display_name(user),
                "title": "Reset your password",
                "reset_url": url,
                "expires_in_minutes": 30,
                "preheader": "Use this link to reset your password.",
            },
            subject=f"Reset your {settings.PROJECT_NAME} password",
        )

    @classmethod
    def send_google_account_email(cls, user: Any) -> bool:
        return cls.send(
            "google_account",
            user.email,
            {
                "user_name": _display_name(user),
                "title": "This account uses Google sign-in",
                "login_url": f"{settings.FRONTEND_URL.rstrip('/')}/login",
                "preheader": "You signed up with Google. Continue with Google.",
            },
            subject=f"How to sign in to {settings.PROJECT_NAME}",
        )

    @classmethod
    def send_welcome_email(cls, user: Any) -> bool:
        return cls.send(
            "welcome",
            user.email,
            {
                "user_name": _display_name(user),
                "title": f"Welcome to {settings.PROJECT_NAME}",
                "content": (
                    "Your wallet is ready. You can now deposit, send, receive, "
                    "and pay from one place."
                ),
                "cta_url": f"{settings.FRONTEND_URL.rstrip('/')}/wallet",
                "cta_label": "Open my wallet",
                "preheader": f"Welcome to {settings.PROJECT_NAME}.",
            },
            subject=f"Welcome to {settings.PROJECT_NAME}",
        )

    @classmethod
    def send_security_alert_email(cls, user: Any, title: str, message: str) -> bool:
        return cls.send(
            "security_alert",
            user.email,
            {
                "user_name": _display_name(user),
                "title": title,
                "content": message,
                "preheader": title,
            },
            subject=f"{settings.PROJECT_NAME} security alert: {title}",
        )

    @classmethod
    def send_subscription_reminder_email(
        cls,
        user: Any,
        *,
        provider_name: str,
        amount_minor: int,
        currency: str,
        due_date: str,
        days_until_due: int,
        shortfall_minor: int = 0,
    ) -> bool:
        amount = _format_minor(amount_minor, currency)
        shortfall = _format_minor(shortfall_minor, currency) if shortfall_minor else ""
        return cls.send(
            "subscription_reminder",
            user.email,
            {
                "user_name": _display_name(user),
                "title": f"{provider_name} is due soon",
                "provider_name": provider_name,
                "amount": amount,
                "due_date": due_date,
                "days_until_due": days_until_due,
                "shortfall": shortfall,
                "cta_url": f"{settings.FRONTEND_URL.rstrip('/')}/subscriptions",
                "cta_label": "Review subscriptions",
                "preheader": f"{provider_name} ({amount}) is due in {days_until_due} day(s).",
            },
            subject=f"{provider_name} is due in {days_until_due} day(s)",
        )

    @classmethod
    def send_low_balance_email(
        cls,
        user: Any,
        *,
        required_minor: int,
        available_minor: int,
        currency: str,
    ) -> bool:
        return cls.send(
            "low_balance",
            user.email,
            {
                "user_name": _display_name(user),
                "title": "Your wallet balance is running low",
                "required": _format_minor(required_minor, currency),
                "available": _format_minor(available_minor, currency),
                "cta_url": f"{settings.FRONTEND_URL.rstrip('/')}/wallet/deposit",
                "cta_label": "Add money",
                "preheader": "You may not have enough for your upcoming subscriptions.",
            },
            subject=f"{settings.PROJECT_NAME}: low balance alert",
        )

    @classmethod
    def send_generic_email(
        cls,
        user: Any,
        *,
        title: str,
        content: str,
        cta_url: str = "",
        cta_label: str = "Continue",
        subject: str | None = None,
    ) -> bool:
        return cls.send(
            "generic",
            user.email,
            {
                "user_name": _display_name(user),
                "title": title,
                "content": content,
                "cta_url": cta_url,
                "cta_label": cta_label,
                "preheader": title,
            },
            subject=subject or title,
        )
