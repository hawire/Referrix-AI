"""FastAPI application entrypoint for Referrix AI."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.security import validate_jwt_configuration
from app.core.security_middleware import SecurityHeadersMiddleware
from app.db.session import dispose_engine, init_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage startup security/database validation and graceful shutdown."""
    settings = get_settings()
    if settings.is_production:
        validate_jwt_configuration(settings)
        if not settings.has_secure_cors_for_production:
            raise ValueError(
                "CORS_ORIGINS must specify explicit https:// origins (no wildcards or localhost) in production."
            )
    if settings.is_database_configured:
        init_engine(settings)
    try:
        yield
    finally:
        dispose_engine()


def create_application() -> FastAPI:
    """Construct and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="AI-powered multi-hospital patient referral coordination platform.",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    @application.get("/", tags=["root"], summary="Service overview")
    def root() -> dict[str, str]:
        """Return minimal service metadata and health endpoint reference."""
        return {
            "service": settings.APP_NAME,
            "version": settings.APP_VERSION,
            "health": f"{settings.API_V1_PREFIX}/health",
        }

    return application


app = create_application()
