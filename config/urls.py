from django.db import connection
from django.http import JsonResponse
from django.urls import include, path


def health(_request):
    """Unauthenticated readiness check: succeeds once the database is migrated."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM warehouse_location")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/", health),
    path("api/", include("accounts.urls")),
    path("api/", include("warehouse.urls")),
]
