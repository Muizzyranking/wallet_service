from django.core.management.base import BaseCommand

from apps.wallet.models import Wallet
from apps.wallet.services import WalletService


class Command(BaseCommand):
    help = "Compare cached wallet balances with the double-entry ledger."

    def add_arguments(self, parser):
        parser.add_argument(
            "--fix",
            action="store_true",
            help="Set the cached balance to the ledger balance when they differ.",
        )

    def handle(self, *args, **options):
        mismatches = 0
        checked = 0

        for wallet in Wallet.objects.select_related("ledger_account", "user").iterator():
            if not hasattr(wallet, "ledger_account"):
                self.stdout.write(
                    self.style.WARNING(
                        f"Wallet {wallet.pk} ({wallet.user.email}) has no ledger account"
                    )
                )
                continue

            checked += 1
            result = WalletService.reconcile_wallet(wallet)
            if not result["matches"]:
                mismatches += 1
                self.stdout.write(
                    self.style.ERROR(
                        f"Mismatch wallet={wallet.pk} user={wallet.user.email} "
                        f"currency={wallet.currency} cached={result['cached_balance']} "
                        f"ledger={result['ledger_balance']} diff={result['difference']}"
                    )
                )
                if options["fix"]:
                    wallet.balance = result["ledger_balance"]
                    wallet.save(update_fields=["balance", "updated_at"])
                    self.stdout.write(
                        self.style.SUCCESS(f"Fixed wallet {wallet.pk}")
                    )

        self.stdout.write(
            self.style.SUCCESS(
                f"Checked {checked} wallets, found {mismatches} mismatch(es)"
            )
        )
