from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import path, re_path

from apps.core.api import api

admin.site.site_header = f"{settings.PROJECT_NAME} Administration"
admin.site.site_title = f"{settings.PROJECT_NAME} Admin"
admin.site.index_title = "Operations"


def health(request):
    database = "ok"
    try:
        connection.ensure_connection()
    except Exception:  # noqa: BLE001
        database = "error"

    return JsonResponse(
        {
            "message": "Service healthy" if database == "ok" else "Service degraded",
            "data": {"status": "ok" if database == "ok" else "degraded", "database": database},
            "meta": None,
            "errors": None,
        },
        status=200 if database == "ok" else 503,
    )


def api_not_found(request):
    return JsonResponse(
        {
            "message": "Resource not found",
            "data": None,
            "meta": None,
            "errors": None,
        },
        status=404,
    )


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/", api.urls),
    re_path(r"^api(?:/.*)?$", api_not_found),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
