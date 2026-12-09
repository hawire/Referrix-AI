"""Provider-independent contracts, validation schemas, exceptions, and secret sanitization."""

from abc import ABC, abstractmethod
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field

AIRole = Literal["system", "user", "assistant"]

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_GOOG_HEADER_RE = re.compile(r"(x-goog-api-key:\s*)[A-Za-z0-9._\-]+", re.IGNORECASE)
_SK_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b")
_KPROJ_KEY_RE = re.compile(r"\bk-proj-[A-Za-z0-9_\-]{8,}\b")
_G_KEY_RE = re.compile(r"\bAIza[A-Za-z0-9_\-]{12,}\b")
_QUERY_KEY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s]+", re.IGNORECASE)


def sanitize_provider_error_text(raw: str, secrets: tuple[str | None, ...] = ()) -> str:
    """Strip any credential-like substrings or API keys from error messages."""
    cleaned = raw or ""
    for secret in secrets:
        if secret and secret.strip():
            cleaned = cleaned.replace(secret.strip(), "[REDACTED]")
    cleaned = _BEARER_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _GOOG_HEADER_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _SK_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    cleaned = _KPROJ_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    cleaned = _G_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    cleaned = _QUERY_KEY_RE.sub(r"\1[REDACTED]", cleaned)
    return cleaned.strip()


def parse_retry_after_seconds(header_value: str | None) -> int | None:
    """Parse integer retry-after delay in seconds when provided cleanly."""
    if not header_value:
        return None
    try:
        parsed = int(float(header_value.strip()))
    except ValueError:
        return None
    return parsed if parsed > 0 else None


class AIChatTurn(BaseModel):
    """Single prompt message passed to an AI provider."""

    role: AIRole
    content: str = Field(min_length=1)


class AICompletionRequest(BaseModel):
    """Validated completion request forwarded to a backend AI provider."""

    messages: list[AIChatTurn] = Field(min_length=1)
    model: str | None = None
    max_tokens: int = Field(default=700, ge=64, le=4096)
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)


class AITokenUsage(BaseModel):
    """Normalized token accounting returned by an AI provider."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class AICompletionResponse(BaseModel):
    """Validated assistant response returned by an AI provider."""

    content: str = Field(min_length=1)
    provider_name: str
    model_name: str
    finish_reason: str | None = None
    usage: AITokenUsage | None = None
    response_id: str | None = None


class AIStructuredCompletionRequest(BaseModel):
    """Constrained JSON schema completion request for structured clinical extraction."""

    messages: list[AIChatTurn] = Field(min_length=1)
    schema_name: str = Field(min_length=1, max_length=64)
    json_schema: dict[str, Any]
    model: str | None = None
    max_tokens: int = Field(default=1600, ge=256, le=4096)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)


class AIStructuredCompletionResponse(BaseModel):
    """Validated structured JSON response returned by an AI provider."""

    parsed_payload: dict[str, Any]
    provider_name: str
    model_name: str
    finish_reason: str | None = None
    usage: AITokenUsage | None = None
    response_id: str | None = None
    structured_mode: Literal["json_schema", "json_object_fallback", "chat_json_fallback"]


class AIProviderStatus(BaseModel):
    """Non-sensitive AI readiness metadata safe to expose to authenticated liaisons."""

    provider: str
    model: str
    available: bool
    status: Literal["configured", "not_configured"]
    message: str


class AIProviderError(Exception):
    """Base error raised for backend AI provider configuration or execution failures."""


class AINotConfiguredError(AIProviderError):
    """Raised when required provider API credentials or model settings are missing."""


class AIProviderTimeoutError(AIProviderError):
    """Raised when the upstream AI provider fails to respond before the configured timeout."""


class AIProviderRateLimitError(AIProviderError):
    """Raised when the AI provider throttles requests (HTTP 429)."""

    def __init__(self, message: str, *, retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class AIProviderContextLimitError(AIProviderError):
    """Raised when the prompt exceeds the provider/model context window."""


class AIProviderResponseError(AIProviderError):
    """Raised when the provider returns malformed, empty, or refused output."""


class AIProviderUpstreamError(AIProviderError):
    """Raised when the provider fails with auth, network, or 5xx upstream errors."""


class AIProviderAuthenticationError(AIProviderUpstreamError):
    """Raised when the provider rejects API credentials (HTTP 401/403)."""


class AIProviderQuotaError(AIProviderError):
    """Raised when the provider account has exhausted quota or billing limits."""


class AIProviderModelError(AIProviderUpstreamError):
    """Raised when the configured model is missing or inaccessible (HTTP 404)."""


class AIProviderClient(ABC):
    """Abstract interface decoupling conversation orchestration from concrete LLM vendors."""

    provider_name: str
    model_name: str

    @abstractmethod
    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        """Generate a validated assistant reply for the bounded prompt messages."""

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        """Default validated JSON fallback when a custom provider uses plain chat completion."""
        fallback_req = AICompletionRequest(
            messages=request.messages,
            model=request.model,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
        )
        reply = self.generate_chat_completion(fallback_req)
        parsed = parse_strict_json_object(reply.content)
        return AIStructuredCompletionResponse(
            parsed_payload=parsed,
            provider_name=reply.provider_name,
            model_name=reply.model_name,
            finish_reason=reply.finish_reason,
            usage=reply.usage,
            response_id=reply.response_id,
            structured_mode="chat_json_fallback",
        )


def parse_strict_json_object(raw_text: str) -> dict[str, Any]:
    """Parse strict JSON object output, stripping optional markdown fences without trusting invalid data."""
    candidate = (raw_text or "").strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()
    try:
        loaded = json.loads(candidate)
    except ValueError as exc:
        raise AIProviderResponseError(
            "AI structured extraction returned invalid JSON output."
        ) from exc
    if not isinstance(loaded, dict):
        raise AIProviderResponseError(
            "AI structured extraction must return a JSON object."
        )
    return loaded
