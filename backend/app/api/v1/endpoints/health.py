"""Health-check endpoint for verifying backend readiness."""

from datetime import datetime, timezone
from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Service health check")
def health_check() -> HealthResponse:
    """Return service availability and runtime environment metadata."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        phase="Phase 1 - Project Architecture and Initialization",
        database="pending_phase_2",
        timestamp=datetime.now(timezone.utc),
    )
