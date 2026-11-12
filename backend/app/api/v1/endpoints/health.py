"""Health-check endpoint for verifying backend and PostgreSQL readiness."""

from datetime import datetime, timezone
from fastapi import APIRouter

from app.core.config import get_settings
from app.db.session import check_database_health
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check() -> HealthResponse:
    """Return service availability, runtime metadata, and real database status."""
    settings = get_settings()
    db_status, db_detail = check_database_health(settings)
    overall_status = "ok" if db_status == "connected" else "degraded"

    return HealthResponse(
        status=overall_status,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        phase=settings.APP_PHASE,
        database=db_status,
        database_detail=db_detail,
        timestamp=datetime.now(timezone.utc),
    )
