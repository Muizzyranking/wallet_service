import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("wallet")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "reserve-due-subscriptions": {
        "task": "apps.subscriptions.tasks.reserve_due_subscriptions",
        "schedule": crontab(hour=6, minute=0),
    },
    "send-subscription-reminders": {
        "task": "apps.subscriptions.tasks.send_subscription_reminders",
        "schedule": crontab(hour=7, minute=0),
    },
}
