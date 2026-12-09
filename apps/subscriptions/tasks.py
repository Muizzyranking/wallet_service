import logging

from celery import shared_task

from apps.subscriptions.services import SubscriptionService

logger = logging.getLogger(__name__)


@shared_task
def reserve_due_subscriptions() -> int:
    created = SubscriptionService.reserve_due_subscriptions()
    logger.info("Reserved funds for %s subscriptions", created)
    return created


@shared_task
def send_subscription_reminders() -> int:
    sent = SubscriptionService.send_reminders()
    logger.info("Sent %s subscription reminders", sent)
    return sent
