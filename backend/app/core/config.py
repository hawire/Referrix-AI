"""Application settings loaded from environment variables."""

from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the Referrix AI backend."""

    APP_NAME: str = "Referrix AI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    APP_PHASE: str = "Phase 2 - Database and Backend Foundation"
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL configuration (never hardcode real credentials here)
    DATABASE_URL: str | None = Field(default=None)
    TEST_DATABASE_URL: str | None = Field(default=None)
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)
    DB_ECHO: bool = False

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def is_database_configured(self) -> bool:
        """Return True when a non-empty database URL is configured."""
        return bool(self.DATABASE_URL and self.DATABASE_URL.strip())


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
