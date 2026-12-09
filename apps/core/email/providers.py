import logging
from abc import ABC, abstractmethod

from django.conf import settings

from apps.core.exceptions import APIException
from apps.core.models import EmailLog

logger = logging.getLogger(__name__)


class BaseEmailProvider(ABC):
    name = "base"

    @abstractmethod
    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        template: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        raise NotImplementedError


class StubEmailProvider(BaseEmailProvider):
    """Development provider. Logs the message and records it in the DB."""

    name = "stub"

    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        template: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        logger.info(
            "email.stub to=%s subject=%s template=%s",
            to,
            subject,
            template,
        )
        EmailLog.objects.create(
            to_email=to,
            subject=subject,
            template=template,
            provider=self.name,
            status=EmailLog.Status.SENT,
        )


class APIEmailProvider(BaseEmailProvider):
    """
    HTTP API email provider.
    The rest of the application only depends on this interface, so swapping
    providers does not touch business logic.
    """

    name = "api"

    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        template: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        if not settings.EMAIL_API_URL:
            raise APIException("Email API is not configured", 503)

        # TODO: implement the provider call with httpx, for example:
        #
        # import httpx
        # response = httpx.post(
        #     settings.EMAIL_API_URL,
        #     headers={"Authorization": f"Bearer {settings.EMAIL_API_KEY}"},
        #     json={
        #         "from": settings.DEFAULT_FROM_EMAIL,
        #         "to": to,
        #         "subject": subject,
        #         "html": html,
        #         "text": text,
        #     },
        #     timeout=settings.EMAIL_TIMEOUT,
        # )
        # response.raise_for_status()
        #
        # EmailLog.objects.create(...)

        raise NotImplementedError("APIEmailProvider.send has not been implemented yet")


def get_email_provider() -> BaseEmailProvider:
    provider = (settings.EMAIL_PROVIDER or "stub").lower()
    if provider == "api":
        return APIEmailProvider()
    return StubEmailProvider()
