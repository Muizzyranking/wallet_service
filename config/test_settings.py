from config.settings import *  # noqa: F403

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "wallet-tests",
    }
}

ALLOWED_HOSTS = ["*"]
CELERY_TASK_ALWAYS_EAGER = True
EMAIL_PROVIDER = "stub"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
