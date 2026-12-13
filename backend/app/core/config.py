"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT_DIR = Path(__file__).resolve().parent.parent.parent

ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512"})
ALLOWED_AI_PROVIDERS = frozenset({"gemini", "openai", "openai_compatible"})
PLACEHOLDER_SECRET_MARKERS = (
    "replace-with",
    "changeme",
    "your-secret",
    "your-openai",
    "your-gemini",
    "your-google",
    "your-api-key",
    "example-secret",
    "sk-example",
    "aiza-example",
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
    GEMINI_API_KEY: str | None = Field(default=None)
    OPENAI_API_KEY: str | None = Field(default=None)
    AI_MODEL: str | None = Field(default=None)
    GEMINI_MODEL: str = Field(default="gemini-3.5-flash-lite")
    OPENAI_MODEL: str = Field(default="gpt-4o-mini")
    AI_BASE_URL: str | None = Field(default=None)
    GEMINI_BASE_URL: str | None = Field(default=None)
    AI_EXTRACTION_PROVIDER: str = Field(default="")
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
    SUPER_ADMIN_BOOTSTRAP_TOKEN: str | None = Field(default=None)
    BOOTSTRAP_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=5, ge=1, le=50)
    BOOTSTRAP_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=300, ge=30, le=3600)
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

        if provider in ALLOWED_AI_PROVIDERS and not cls._is_valid_provider_url(base_url):
            return (
                f"{base_url_env_var} must be configured with an https:// endpoint "
                f"(or local http://127.0.0.1 / http://localhost) for {provider}."
            )

        return None

    def _resolve_provider_api_key(self, provider: str) -> str | None:
        if provider == "gemini":
            candidate = (self.GEMINI_API_KEY or "").strip() or (self.AI_API_KEY or "").strip()
            return candidate or None
        if provider == "openai":
            candidate = (self.OPENAI_API_KEY or "").strip() or (self.AI_API_KEY or "").strip()
            return candidate or None
        candidate = (self.AI_API_KEY or "").strip() or (self.OPENAI_API_KEY or "").strip()
        return candidate or None

    def _resolve_provider_model(self, provider: str) -> str:
        if provider == "gemini":
            return (self.AI_MODEL or "").strip() or (self.GEMINI_MODEL or "").strip() or "gemini-3.5-flash-lite"
        if provider == "openai":
            return (self.AI_MODEL or "").strip() or (self.OPENAI_MODEL or "").strip() or "gpt-4o-mini"
        return (self.AI_MODEL or "").strip() or (self.OPENAI_MODEL or "").strip()

    def _resolve_provider_base_url(self, provider: str) -> str:
        configured = (self.AI_BASE_URL or "").strip().rstrip("/")
        if provider == "gemini":
            gemini_explicit = (self.GEMINI_BASE_URL or "").strip().rstrip("/")
            if gemini_explicit:
                return gemini_explicit
            if configured:
                lowered = configured.lower()
                if "api.openai.com" not in lowered and "/v1beta/openai" not in lowered:
                    return configured
            return "https://generativelanguage.googleapis.com/v1beta"
        if provider == "openai":
            if configured and "generativelanguage.googleapis.com" not in configured.lower():
                return configured
            return "https://api.openai.com/v1"
        return configured

    @staticmethod
    def _validation_hints(provider: str, *, extraction: bool = False) -> tuple[str, str, str]:
        if provider == "gemini":
            key_hint = (
                "GEMINI_API_KEY, AI_API_KEY, or AI_EXTRACTION_API_KEY"
                if extraction
                else "GEMINI_API_KEY (or AI_API_KEY)"
            )
            model_hint = (
                "GEMINI_MODEL, AI_MODEL, or AI_EXTRACTION_MODEL"
                if extraction
                else "GEMINI_MODEL or AI_MODEL"
            )
            url_hint = "AI_EXTRACTION_BASE_URL / GEMINI_BASE_URL" if extraction else "GEMINI_BASE_URL / AI_BASE_URL"
            return key_hint, model_hint, url_hint

        key_hint = (
            "OPENAI_API_KEY, AI_API_KEY, or AI_EXTRACTION_API_KEY"
            if extraction
            else "OPENAI_API_KEY (or AI_API_KEY)"
        )
        model_hint = (
            "OPENAI_MODEL, AI_MODEL, or AI_EXTRACTION_MODEL"
            if extraction
            else "OPENAI_MODEL or AI_MODEL"
        )
        url_hint = "AI_EXTRACTION_BASE_URL / AI_BASE_URL" if extraction else "AI_BASE_URL"
        return key_hint, model_hint, url_hint

    @property
    def effective_ai_provider(self) -> str:
        """Return normalized configured AI provider identifier."""
        normalized = (self.AI_PROVIDER or "openai").strip().lower()
        return normalized or "openai"

    @property
    def effective_ai_api_key(self) -> str | None:
        """Resolve the backend-only API key for the configured AI provider."""
        return self._resolve_provider_api_key(self.effective_ai_provider)

    @property
    def effective_ai_model(self) -> str:
        """Resolve active model identifier configured for AI completions."""
        return self._resolve_provider_model(self.effective_ai_provider)

    @property
    def effective_ai_base_url(self) -> str:
        """Resolve configured provider API base URL."""
        return self._resolve_provider_base_url(self.effective_ai_provider)

    @property
    def ai_configuration_issue(self) -> str | None:
        """Return a safe configuration validation error when AI is not ready, else None."""
        provider = self.effective_ai_provider
        key_hint, model_hint, url_hint = self._validation_hints(provider, extraction=False)
        return self._validate_provider_configuration(
            provider=provider,
            raw_provider_setting=self.AI_PROVIDER,
            api_key=self.effective_ai_api_key,
            model=self.effective_ai_model,
            base_url=self.effective_ai_base_url,
            provider_env_var="AI_PROVIDER",
            key_env_hint=key_hint,
            model_env_hint=model_hint,
            base_url_env_var=url_hint,
        )

    @property
    def is_ai_configured(self) -> bool:
        """Return True when the backend AI provider passes configuration checks."""
        return self.ai_configuration_issue is None

    @property
    def effective_extraction_provider(self) -> str:
        """Return normalized extraction AI provider, defaulting to effective_ai_provider."""
        normalized = (self.AI_EXTRACTION_PROVIDER or "").strip().lower()
        if not normalized:
            return self.effective_ai_provider
        return normalized

    @property
    def effective_extraction_api_key(self) -> str | None:
        """Resolve backend-only API key for Phase 7 structured extraction."""
        explicit = (self.AI_EXTRACTION_API_KEY or "").strip()
        if explicit:
            return explicit
        return self._resolve_provider_api_key(self.effective_extraction_provider)

    @property
    def effective_extraction_model(self) -> str:
        """Resolve configured model identifier for Phase 7 structured extraction."""
        explicit = (self.AI_EXTRACTION_MODEL or "").strip()
        if explicit:
            return explicit
        return self._resolve_provider_model(self.effective_extraction_provider)

    @property
    def effective_extraction_base_url(self) -> str:
        """Resolve endpoint base URL for Phase 7 structured extraction."""
        provider = self.effective_extraction_provider
        explicit = (self.AI_EXTRACTION_BASE_URL or "").strip().rstrip("/")
        if provider == "gemini":
            if explicit and "api.openai.com" not in explicit.lower() and "/v1beta/openai" not in explicit.lower():
                return explicit
            return self._resolve_provider_base_url("gemini")
        if provider == "openai":
            if explicit and "generativelanguage.googleapis.com" not in explicit.lower():
                return explicit
            return self._resolve_provider_base_url("openai")
        if explicit:
            return explicit
        return self._resolve_provider_base_url(provider)

    @property
    def extraction_ai_configuration_issue(self) -> str | None:
        """Return a safe configuration validation error for Phase 7 extraction AI, else None."""
        provider = self.effective_extraction_provider
        key_hint, model_hint, url_hint = self._validation_hints(provider, extraction=True)
        return self._validate_provider_configuration(
            provider=provider,
            raw_provider_setting=self.AI_EXTRACTION_PROVIDER or self.AI_PROVIDER,
            api_key=self.effective_extraction_api_key,
            model=self.effective_extraction_model,
            base_url=self.effective_extraction_base_url,
            provider_env_var="AI_EXTRACTION_PROVIDER",
            key_env_hint=key_hint,
            model_env_hint=model_hint,
            base_url_env_var=url_hint,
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

    @property
    def effective_super_admin_bootstrap_token(self) -> str | None:
        """Return validated high-entropy bootstrap token when explicitly configured, else None (fail closed)."""
        raw = (self.SUPER_ADMIN_BOOTSTRAP_TOKEN or "").strip()
        if not raw or len(raw) < 32 or len(set(raw)) < 10:
            return None
        lowered = raw.lower()
        if any(marker in lowered for marker in PLACEHOLDER_SECRET_MARKERS):
            return None
        if any(marker in lowered for marker in DEV_SECRET_MARKERS):
            return None
        return raw

    @property
    def is_super_admin_bootstrap_enabled(self) -> bool:
        """Return True only when a strong SUPER_ADMIN_BOOTSTRAP_TOKEN is explicitly configured."""
        return self.effective_super_admin_bootstrap_token is not None


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
