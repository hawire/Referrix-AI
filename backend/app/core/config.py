"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT_DIR = Path(__file__).resolve().parent.parent.parent

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
ALLOWED_AI_PROVIDERS = frozenset({"openai", "openai_compatible"})
PLACEHOLDER_SECRET_MARKERS = (
    "replace-with",
    "changeme",
    "your-secret",
    "your-openai",
    "your-api-key",
    "example-secret",
    "sk-example",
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

    # AI Provider & Conversation Memory settings (backend-only, never expose keys)
    AI_PROVIDER: str = Field(default="openai")
    AI_API_KEY: str | None = Field(default=None)
    OPENAI_API_KEY: str | None = Field(default=None)
    AI_MODEL: str | None = Field(default=None)
    OPENAI_MODEL: str = Field(default="gpt-4o-mini")
    AI_BASE_URL: str | None = Field(default=None)
    AI_EXTRACTION_PROVIDER: str = Field(default="openai")
    AI_EXTRACTION_API_KEY: str | None = Field(default=None)
    AI_EXTRACTION_MODEL: str | None = Field(default=None)
    AI_EXTRACTION_BASE_URL: str | None = Field(default=None)
    AI_TIMEOUT_SECONDS: float = Field(default=25.0, ge=1.0, le=120.0)
    AI_MAX_OUTPUT_TOKENS: int = Field(default=700, ge=64, le=4096)
    AI_EXTRACTION_MAX_OUTPUT_TOKENS: int = Field(default=1600, ge=256, le=4096)
    AI_TEMPERATURE: float = Field(default=0.2, ge=0.0, le=1.0)
    AI_MEMORY_MAX_CONTEXT_TOKENS: int = Field(default=3200, ge=256, le=32000)
    AI_MEMORY_RECENT_WINDOW_MESSAGES: int = Field(default=10, ge=2, le=50)
    AI_MEMORY_COMPACTION_THRESHOLD_MESSAGES: int = Field(default=12, ge=4, le=100)
    AI_MEMORY_SUMMARY_MAX_CHARS: int = Field(default=1500, ge=200, le=6000)

    # Phase 8 Private Document Storage & Phases 12-14 Notifications / Security / Production
    STORAGE_ROOT: str = Field(default="storage")
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=15, ge=3, le=200)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=300, ge=30, le=3600)
    ETHIO_TELECOM_SMS_ENABLED: bool = False
    ETHIO_TELECOM_SMS_API_URL: str | None = Field(default=None)
    ETHIO_TELECOM_SMS_API_KEY: str | None = Field(default=None)
    ETHIO_TELECOM_SMS_SENDER_ID: str = Field(default="ReferrixAI")
    EMAIL_NOTIFICATIONS_ENABLED: bool = False
    SMTP_HOST: str | None = Field(default=None)
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_FROM_EMAIL: str | None = Field(default=None)

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        """Restrict JWT signing algorithms to strong symmetric HMAC algorithms."""
        normalized = value.strip().upper()
        if normalized not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(f"Unsupported JWT_ALGORITHM '{value}'. Allowed: {sorted(ALLOWED_JWT_ALGORITHMS)}.")
        return normalized

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT_DIR / ".env",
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

    @staticmethod
    def _is_valid_provider_url(url: str) -> bool:
        return (
            url.startswith("https://")
            or url.startswith("http://localhost")
            or url.startswith("http://127.0.0.1")
        )

    @classmethod
    def _validate_provider_configuration(
        cls,
        *,
        provider: str,
        raw_provider_setting: str,
        api_key: str | None,
        model: str,
        base_url: str,
        provider_env_var: str,
        key_env_hint: str,
        model_env_hint: str,
        base_url_env_var: str,
    ) -> str | None:
        if provider not in ALLOWED_AI_PROVIDERS:
            return (
                f"Unsupported {provider_env_var} '{raw_provider_setting}'. "
                f"Supported providers: {', '.join(sorted(ALLOWED_AI_PROVIDERS))}."
            )

        if not api_key:
            return (
                f"AI provider '{provider}' is not configured on the backend: "
                f"set {key_env_hint} in backend/.env to activate live responses."
            )

        lowered_key = api_key.lower()
        if any(marker in lowered_key for marker in PLACEHOLDER_SECRET_MARKERS) or len(api_key) < 12:
            return (
                "AI provider API key appears to be a placeholder or malformed value. "
                f"Update {key_env_hint} in backend/.env with a valid credential."
            )

        if not model:
            return f"AI model is not configured: set {model_env_hint} in backend/.env."

        if provider in {"openai", "openai_compatible"} and not cls._is_valid_provider_url(base_url):
            return (
                f"{base_url_env_var} must be configured with an https:// endpoint "
                f"(or local http://127.0.0.1 / http://localhost) for {provider}."
            )

        return None

    @property
    def effective_ai_provider(self) -> str:
        """Return normalized configured AI provider identifier."""
        return (self.AI_PROVIDER or "openai").strip().lower()

    @property
    def effective_ai_api_key(self) -> str | None:
        """Resolve the backend-only API key for the configured AI provider."""
        provider = self.effective_ai_provider
        if provider == "openai":
            candidate = (self.OPENAI_API_KEY or "").strip() or (self.AI_API_KEY or "").strip()
            return candidate or None
        candidate = (self.AI_API_KEY or "").strip() or (self.OPENAI_API_KEY or "").strip()
        return candidate or None

    @property
    def effective_ai_model(self) -> str:
        """Resolve active model identifier configured for AI completions."""
        if self.effective_ai_provider == "openai":
            return (self.AI_MODEL or "").strip() or (self.OPENAI_MODEL or "").strip() or "gpt-4o-mini"
        return (self.AI_MODEL or "").strip() or (self.OPENAI_MODEL or "").strip()

    @property
    def effective_ai_base_url(self) -> str:
        """Resolve configured OpenAI or OpenAI-compatible provider base URL."""
        configured = (self.AI_BASE_URL or "").strip().rstrip("/")
        if configured:
            return configured
        if self.effective_ai_provider == "openai":
            return "https://api.openai.com/v1"
        return ""

    @property
    def ai_configuration_issue(self) -> str | None:
        """Return a safe configuration validation error when AI is not ready, else None."""
        provider = self.effective_ai_provider
        return self._validate_provider_configuration(
            provider=provider,
            raw_provider_setting=self.AI_PROVIDER,
            api_key=self.effective_ai_api_key,
            model=self.effective_ai_model,
            base_url=self.effective_ai_base_url,
            provider_env_var="AI_PROVIDER",
            key_env_hint="OPENAI_API_KEY (or AI_API_KEY)",
            model_env_hint="OPENAI_MODEL or AI_MODEL",
            base_url_env_var="AI_BASE_URL",
        )

    @property
    def is_ai_configured(self) -> bool:
        """Return True when the backend AI provider passes configuration checks."""
        return self.ai_configuration_issue is None

    @property
    def effective_extraction_provider(self) -> str:
        """Return normalized Phase 7 extraction AI provider (unified OpenAI by default)."""
        return (self.AI_EXTRACTION_PROVIDER or "").strip().lower() or self.effective_ai_provider

    @property
    def effective_extraction_api_key(self) -> str | None:
        """Resolve backend-only OpenAI API key for Phase 7 structured extraction."""
        explicit = (self.AI_EXTRACTION_API_KEY or "").strip()
        if explicit:
            return explicit
        return self.effective_ai_api_key

    @property
    def effective_extraction_model(self) -> str:
        """Resolve configured model identifier for Phase 7 structured extraction."""
        explicit = (self.AI_EXTRACTION_MODEL or "").strip()
        if explicit:
            return explicit
        return self.effective_ai_model

    @property
    def effective_extraction_base_url(self) -> str:
        """Resolve endpoint base URL for Phase 7 structured extraction."""
        explicit = (self.AI_EXTRACTION_BASE_URL or "").strip().rstrip("/")
        if explicit:
            return explicit
        configured = (self.AI_BASE_URL or "").strip().rstrip("/")
        if configured:
            return configured
        if self.effective_extraction_provider == "openai":
            return "https://api.openai.com/v1"
        return self.effective_ai_base_url

    @property
    def extraction_ai_configuration_issue(self) -> str | None:
        """Return a safe configuration validation error for Phase 7 extraction AI, else None."""
        provider = self.effective_extraction_provider
        return self._validate_provider_configuration(
            provider=provider,
            raw_provider_setting=self.AI_EXTRACTION_PROVIDER,
            api_key=self.effective_extraction_api_key,
            model=self.effective_extraction_model,
            base_url=self.effective_extraction_base_url,
            provider_env_var="AI_EXTRACTION_PROVIDER",
            key_env_hint="OPENAI_API_KEY, AI_API_KEY, or AI_EXTRACTION_API_KEY",
            model_env_hint="OPENAI_MODEL, AI_MODEL, or AI_EXTRACTION_MODEL",
            base_url_env_var="AI_EXTRACTION_BASE_URL / AI_BASE_URL",
        )

    @property
    def is_extraction_ai_configured(self) -> bool:
        """Return True when the backend extraction AI provider passes configuration checks."""
        return self.extraction_ai_configuration_issue is None

    @property
    def resolved_storage_root(self) -> Path:
        """Return canonical absolute path for private server-side document storage."""
        candidate = Path(self.STORAGE_ROOT.strip() or "storage")
        if not candidate.is_absolute():
            candidate = BACKEND_ROOT_DIR / candidate
        return candidate.resolve()

    @property
    def has_secure_cors_for_production(self) -> bool:
        """Reject wildcard or localhost CORS origins when running in production."""
        origins = self.cors_origins_list
        if not origins:
            return False
        if "*" in origins:
            return False
        if self.is_production:
            return all(
                origin.startswith("https://")
                and "localhost" not in origin
                and "127.0.0.1" not in origin
                for origin in origins
            )
        return True


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
