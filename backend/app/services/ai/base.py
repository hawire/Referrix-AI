"""Provider-independent contracts, validation schemas, exceptions, and secret sanitization."""

from abc import ABC, abstractmethod
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

AIRole = Literal["system", "user", "assistant", "tool"]

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_GOOG_HEADER_RE = re.compile(r"(x-goog-api-key:\s*)[A-Za-z0-9._\-]+", re.IGNORECASE)
_SK_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b")
_KPROJ_KEY_RE = re.compile(r"\bk-proj-[A-Za-z0-9_\-]{8,}\b")
_G_KEY_RE = re.compile(r"\bAIza[A-Za-z0-9_\-]{12,}\b")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")
_DB_URL_RE = re.compile(
    r"\bpostgres(?:ql)?(?:\+[a-z0-9_]+)?://[^\s@\"']+@[^\s\"']+",
    re.IGNORECASE,
)
_QUERY_KEY_RE = re.compile(r"([?&](?:key|api_key|token)=)[^&\s]+", re.IGNORECASE)
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\(?:[^\s\"'<>|]+)")
_POSIX_SYS_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9:])/(?:app|var|etc|home|Users|tmp|usr|opt|srv|root|proc)(?:/[^\s\"']+)+"
)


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
    cleaned = _JWT_RE.sub("[REDACTED_TOKEN]", cleaned)
    cleaned = _DB_URL_RE.sub("[REDACTED_DB_URL]", cleaned)
    cleaned = _QUERY_KEY_RE.sub(r"\1[REDACTED]", cleaned)
    return cleaned.strip()


def sanitize_untrusted_text(raw: str, secrets: tuple[str | None, ...] = ()) -> str:
    """Redact credentials, JWTs, and internal filesystem paths from text."""
    cleaned = sanitize_provider_error_text(raw, secrets)
    cleaned = _WIN_PATH_RE.sub("[REDACTED_PATH]", cleaned)
    cleaned = _POSIX_SYS_PATH_RE.sub("[REDACTED_PATH]", cleaned)
    return cleaned


def sanitize_tool_data(value: Any, secrets: tuple[str | None, ...] = ()) -> Any:
    """Recursively sanitize strings inside tool outputs so secrets/paths never leak."""
    if isinstance(value, str):
        return sanitize_untrusted_text(value, secrets)
    if isinstance(value, list):
        return [sanitize_tool_data(item, secrets) for item in value]
    if isinstance(value, tuple):
        return [sanitize_tool_data(item, secrets) for item in value]
    if isinstance(value, dict):
        return {
            str(key): sanitize_tool_data(val, secrets)
            for key, val in value.items()
        }
    return value


def parse_retry_after_seconds(header_value: str | None) -> int | None:
    """Parse integer retry-after delay in seconds when provided cleanly."""
    if not header_value:
        return None
    try:
        parsed = int(float(header_value.strip()))
    except ValueError:
        return None
    return parsed if parsed > 0 else None


class AIToolDeclaration(BaseModel):
    """Provider-independent schema defining an approved read-only AI tool."""

    name: str = Field(min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_]{1,63}$")
    description: str = Field(min_length=1, max_length=1024)
    parameters: dict[str, Any]


class AIToolCall(BaseModel):
    """Structured function/tool invocation requested by an AI provider."""

    id: str | None = Field(default=None, max_length=120)
    provider_call_id: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    thought_signature: str | None = None


class AIToolResponsePart(BaseModel):
    """Structured function response returned to the AI provider after controlled execution."""

    call_id: str | None = Field(default=None, max_length=120)
    provider_call_id: str | None = Field(default=None, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    response: dict[str, Any]


class AIChatTurn(BaseModel):
    """Single prompt, assistant, or tool-response turn passed to an AI provider."""

    role: AIRole
    content: str = ""
    tool_calls: list[AIToolCall] = Field(default_factory=list)
    tool_results: list[AIToolResponsePart] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_turn_payload(self) -> "AIChatTurn":
        if self.role in {"system", "user"}:
            if len(self.content) < 1:
                raise ValueError(f"Turn with role '{self.role}' requires non-empty content.")
        elif self.role == "assistant":
            if len(self.content) < 1 and not self.tool_calls:
                raise ValueError("Assistant turn requires non-empty content or tool_calls.")
        elif self.role == "tool":
            if not self.tool_results:
                raise ValueError("Tool turn requires at least one tool_results entry.")
        return self


class AICompletionRequest(BaseModel):
    """Validated completion request forwarded to a backend AI provider."""

    messages: list[AIChatTurn] = Field(min_length=1)
    model: str | None = None
    max_tokens: int = Field(default=700, ge=64, le=4096)
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    tools: list[AIToolDeclaration] = Field(default_factory=list)
    tool_mode: Literal["auto", "any", "none"] | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=300.0)


class AITokenUsage(BaseModel):
    """Normalized token accounting returned by an AI provider."""

    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class AICompletionResponse(BaseModel):
    """Validated assistant response (text and/or tool calls) returned by an AI provider."""

    content: str = ""
    tool_calls: list[AIToolCall] = Field(default_factory=list)
    provider_name: str
    model_name: str
    finish_reason: str | None = None
    usage: AITokenUsage | None = None
    response_id: str | None = None

    @model_validator(mode="after")
    def _validate_response_payload(self) -> "AICompletionResponse":
        if not (self.content or "").strip() and not self.tool_calls:
            raise ValueError("Assistant completion requires non-empty text or tool_calls.")
        return self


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


class AIToolError(AIProviderError):
    """Base error raised for allowlist, schema validation, or controlled tool failures."""


class AIToolNotAllowedError(AIToolError):
    """Raised when a requested tool name is unknown, malformed, or not read-only."""


class AIToolValidationError(AIToolError):
    """Raised when tool arguments fail server-side schema validation."""


class AIToolExecutionError(AIToolError):
    """Raised when an approved read-only tool handler fails safely during execution."""


class AIProviderClient(ABC):
    """Abstract interface decoupling conversation orchestration from concrete LLM vendors."""

    provider_name: str
    model_name: str
    supports_tool_calling: bool = False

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
