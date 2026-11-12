"""Application settings loaded from environment variables."""

from functools import lru_cache
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
PLACEHOLDER_SECRET_MARKERS = (
    "replace-with",
    "changeme",
    "your-secret",
    "example-secret",
)
DEV_SECRET_MARKERS = ("referrix-local-dev",)


class Settings(BaseSettings):
    """Typed runtime settings for the Referrix AI backend."""

    APP_NAME: str = "Referrix AI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    APP_PHASE: str = "Phase 3 - Authentication and Super Admin"
    API_V1_PREFIX: str = "/api/v1"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    # PostgreSQL configuration (never hardcode real credentials here)
    DATABASE_URL: str | None = Field(default=None)
    TEST_DATABASE_URL: str | None = Field(default=None)
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=10, ge=0, le=100)
    DB_POOL_TIMEOUT: int = Field(default=30, ge=1, le=120)
    DB_ECHO: bool = False

    # JWT authentication settings (never hardcode a production secret here)
    JWT_SECRET_KEY: str | None = Field(default=None)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1, le=1440)

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        """Restrict JWT signing algorithms to strong symmetric HMAC algorithms."""
        normalized = value.strip().upper()
        if normalized not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(f"Unsupported JWT_ALGORITHM '{value}'. Allowed: {sorted(ALLOWED_JWT_ALGORITHMS)}.")
        return normalized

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

    @property
    def is_production(self) -> bool:
        """Return True when APP_ENV indicates a production deployment."""
        return self.APP_ENV.strip().lower() in {"production", "prod"}

    @property
    def is_jwt_configured(self) -> bool:
        """Return True when JWT_SECRET_KEY is configured and passes strength checks."""
        if not self.JWT_SECRET_KEY:
            return False
        secret = self.JWT_SECRET_KEY.strip()
        if len(secret) < 32:
            return False
        lowered = secret.lower()
        if any(marker in lowered for marker in PLACEHOLDER_SECRET_MARKERS):
            return False
        if self.is_production:
            if any(marker in lowered for marker in DEV_SECRET_MARKERS):
                return False
            if len(set(secret)) < 10:
                return False
        return True


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
