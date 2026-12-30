from django.conf import settings
from django.db import connection
from django.utils import timezone
from ninja import Router

from core.schemas import HealthResponseSchema

router = Router(tags=["System"])


@router.get(
    "/health",
    response={200: HealthResponseSchema, 503: HealthResponseSchema},
    summary="Health check server & database",
    description="Mengecek status server API dan koneksi database MariaDB.",
)
def health_check(request):
    now_local = timezone.localtime(timezone.now()).isoformat()
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return 200, HealthResponseSchema(
            status="ok",
            service="Djayaraya Coffee POS API",
            database="connected",
            timezone=settings.TIME_ZONE,
            timestamp=now_local,
        )
    except Exception as exc:
        return 503, HealthResponseSchema(
            status="error",
            service="Djayaraya Coffee POS API",
            database="disconnected",
            timezone=settings.TIME_ZONE,
            timestamp=now_local,
            detail=str(exc),
        )
