from django.core.management.base import BaseCommand

from apps.subscriptions.models import SubscriptionProvider

PROVIDERS = [
    ("Spotify", "spotify", "music", "https://www.spotify.com"),
    ("YouTube Premium", "youtube-premium", "video", "https://www.youtube.com/premium"),
    ("Netflix", "netflix", "video", "https://www.netflix.com"),
    ("Apple Music", "apple-music", "music", "https://www.apple.com/apple-music/"),
    ("Amazon Prime", "amazon-prime", "video", "https://www.amazon.com/prime"),
    ("Disney+", "disney-plus", "video", "https://www.disneyplus.com"),
    ("ChatGPT Plus", "chatgpt-plus", "productivity", "https://chatgpt.com"),
    ("Microsoft 365", "microsoft-365", "productivity", "https://www.microsoft.com/microsoft-365"),
]


class Command(BaseCommand):
    help = "Seed the subscription provider catalogue."

    def handle(self, *args, **options):
        created = 0
        for name, slug, category, website in PROVIDERS:
            _, was_created = SubscriptionProvider.objects.get_or_create(
                slug=slug,
                defaults={
                    "name": name,
                    "category": category,
                    "website": website,
                },
            )
            created += int(was_created)

        self.stdout.write(
            self.style.SUCCESS(
                f"Subscription providers ready ({created} created, {len(PROVIDERS) - created} existing)"
            )
        )
