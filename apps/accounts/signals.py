import logging

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.accounts.models import User, UserProfile

logger = logging.getLogger(__name__)


@receiver(post_save, sender=User)
def create_user_profile_and_wallet(sender, instance: User, created: bool, **kwargs) -> None:
    if not created:
        return

    UserProfile.objects.get_or_create(user=instance)

    from apps.wallet.services import WalletService

    WalletService.ensure_wallet(instance, currency=settings.DEFAULT_CURRENCY)
    logger.info("Created profile and wallet for %s", instance.email)
