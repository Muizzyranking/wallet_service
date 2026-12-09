from django.core.management.base import BaseCommand

from apps.payments.models import Biller

BILLERS = [
    ("MTN Airtime", "mtn-airtime", "airtime"),
    ("Airtel Airtime", "airtel-airtime", "airtime"),
    ("Glo Airtime", "glo-airtime", "airtime"),
    ("9mobile Airtime", "9mobile-airtime", "airtime"),
    ("MTN Data", "mtn-data", "data"),
    ("Airtel Data", "airtel-data", "data"),
    ("Glo Data", "glo-data", "data"),
    ("9mobile Data", "9mobile-data", "data"),
    ("DSTV", "dstv", "tv"),
    ("GOtv", "gotv", "tv"),
    ("Startimes", "startimes", "tv"),
    ("Electricity", "electricity", "utility"),
]


class Command(BaseCommand):
    help = "Seed the biller catalogue."

    def handle(self, *args, **options):
        created = 0
        for name, slug, category in BILLERS:
            _, was_created = Biller.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "category": category},
            )
            created += int(was_created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Billers ready ({created} created, {len(BILLERS) - created} existing)"
            )
        )
