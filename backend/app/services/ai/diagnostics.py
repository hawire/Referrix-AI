"""Non-destructive, secret-safe OpenAI connectivity and credential diagnostics."""

import json
import sys
from typing import Literal

import httpx
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.services.ai._http import extract_http_error_details
from app.services.ai.base import (
    AIChatTurn,
    AICompletionRequest,
    AIProviderAuthenticationError,
    AIProviderError,
    AIProviderModelError,
    AIProviderQuotaError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
    sanitize_provider_error_text,
)
from app.services.ai.openai_provider import OpenAIChatProvider

DiagnosticCategory = Literal[
    "ok",
    "not_configured",
    "invalid_api_key",
    "model_not_found",
    "insufficient_quota",
    "rate_limited",
    "timeout",
    "connectivity_error",
    "upstream_error",
]


class OpenAIDiagnosticResult(BaseModel):
    """Sanitized OpenAI verification result safe to log or inspect in CLI output."""

    provider: str
    model: str
    base_url: str
    key_present: bool
    key_length: int
    key_prefix_valid: bool
    configuration_issue: str | None
    models_check_passed: bool
    model_accessible: bool
    completion_check_passed: bool
    category: DiagnosticCategory
    http_status: int | None = None
    error_type: str | None = None
    error_code: str | None = None
    detail: str


def run_openai_diagnostics(
    settings: Settings | None = None,
    *,
    run_completion: bool = True,
    transport: httpx.BaseTransport | None = None,
) -> OpenAIDiagnosticResult:
    """Verify configured OpenAI credentials against /models/{model} and /chat/completions without logging secrets."""
    cfg = settings or get_settings()
    provider = cfg.effective_ai_provider
    model = cfg.effective_ai_model
    base_url = cfg.effective_ai_base_url
    api_key = cfg.effective_ai_api_key
    key_present = bool(api_key)
    key_length = len(api_key) if api_key else 0
    key_prefix_valid = bool(api_key and api_key.startswith("sk-"))
    config_issue = cfg.ai_configuration_issue

    if config_issue is not None or not api_key:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=config_issue,
            models_check_passed=False,
            model_accessible=False,
            completion_check_passed=False,
            category="not_configured",
            detail=config_issue or "OPENAI_API_KEY is missing.",
        )

    headers = {"Authorization": f"Bearer {api_key}"}
    model_url = f"{base_url.rstrip('/')}/models/{model}"
    timeout = httpx.Timeout(
        connect=min(10.0, cfg.AI_TIMEOUT_SECONDS),
        read=cfg.AI_TIMEOUT_SECONDS,
        write=min(10.0, cfg.AI_TIMEOUT_SECONDS),
        pool=min(10.0, cfg.AI_TIMEOUT_SECONDS),
    )

    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            resp = client.get(model_url, headers=headers)
    except httpx.TimeoutException:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=False,
            model_accessible=False,
            completion_check_passed=False,
            category="timeout",
            detail=f"Timed out contacting {model_url}.",
        )
    except httpx.HTTPError as exc:
        sanitized = sanitize_provider_error_text(str(exc), (api_key,))
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=False,
            model_accessible=False,
            completion_check_passed=False,
            category="connectivity_error",
            detail=f"Network error contacting OpenAI: {sanitized or exc.__class__.__name__}.",
        )

    if resp.status_code >= 400:
        err_type, err_code, raw_msg = extract_http_error_details(resp)
        sanitized_msg = sanitize_provider_error_text(raw_msg, (api_key,))
        if resp.status_code in {401, 403}:
            format_note = (
                " Configured OPENAI_API_KEY does not begin with 'sk-' (check whether a leading 's' was dropped)."
                if not key_prefix_valid and provider == "openai"
                else ""
            )
            return OpenAIDiagnosticResult(
                provider=provider,
                model=model,
                base_url=base_url,
                key_present=key_present,
                key_length=key_length,
                key_prefix_valid=key_prefix_valid,
                configuration_issue=None,
                models_check_passed=False,
                model_accessible=False,
                completion_check_passed=False,
                category="invalid_api_key",
                http_status=resp.status_code,
                error_type=err_type,
                error_code=err_code,
                detail=(
                    f"OpenAI rejected API credentials (HTTP {resp.status_code}, "
                    f"type={err_type or 'unknown'}, code={err_code or 'unknown'}).{format_note}"
                ),
            )
        if resp.status_code == 404 or err_code == "model_not_found":
            return OpenAIDiagnosticResult(
                provider=provider,
                model=model,
                base_url=base_url,
                key_present=key_present,
                key_length=key_length,
                key_prefix_valid=key_prefix_valid,
                configuration_issue=None,
                models_check_passed=True,
                model_accessible=False,
                completion_check_passed=False,
                category="model_not_found",
                http_status=resp.status_code,
                error_type=err_type,
                error_code=err_code,
                detail=f"Configured model '{model}' was not found or is inaccessible: {sanitized_msg}",
            )
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=False,
            model_accessible=False,
            completion_check_passed=False,
            category="upstream_error",
            http_status=resp.status_code,
            error_type=err_type,
            error_code=err_code,
            detail=f"OpenAI /models/{model} returned HTTP {resp.status_code}: {sanitized_msg}",
        )

    if not run_completion:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="ok",
            http_status=resp.status_code,
            detail=f"Authenticated and verified model '{model}' availability.",
        )

    client = OpenAIChatProvider(
        provider_name=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
        timeout_seconds=cfg.AI_TIMEOUT_SECONDS,
        transport=transport,
    )
    try:
        reply = client.generate_chat_completion(
            AICompletionRequest(
                messages=[AIChatTurn(role="user", content="Reply with OK.")],
                max_tokens=64,
                temperature=0.0,
            )
        )
    except AIProviderAuthenticationError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="invalid_api_key",
            http_status=401,
            detail=str(exc),
        )
    except AIProviderQuotaError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="insufficient_quota",
            http_status=429,
            error_code="insufficient_quota",
            detail=str(exc),
        )
    except AIProviderRateLimitError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="rate_limited",
            http_status=429,
            detail=str(exc),
        )
    except AIProviderModelError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=False,
            completion_check_passed=False,
            category="model_not_found",
            http_status=404,
            detail=str(exc),
        )
    except AIProviderTimeoutError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="timeout",
            detail=str(exc),
        )
    except AIProviderError as exc:
        return OpenAIDiagnosticResult(
            provider=provider,
            model=model,
            base_url=base_url,
            key_present=key_present,
            key_length=key_length,
            key_prefix_valid=key_prefix_valid,
            configuration_issue=None,
            models_check_passed=True,
            model_accessible=True,
            completion_check_passed=False,
            category="upstream_error",
            detail=str(exc),
        )

    return OpenAIDiagnosticResult(
        provider=provider,
        model=reply.model_name,
        base_url=base_url,
        key_present=key_present,
        key_length=key_length,
        key_prefix_valid=key_prefix_valid,
        configuration_issue=None,
        models_check_passed=True,
        model_accessible=True,
        completion_check_passed=True,
        category="ok",
        http_status=200,
        detail=f"Authenticated, accessed model '{reply.model_name}', and completed test prompt.",
    )


def main() -> int:
    """CLI entrypoint printing sanitized JSON diagnostics without exposing credentials."""
    result = run_openai_diagnostics()
    print(json.dumps(result.model_dump(), indent=2))
    return 0 if result.category == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
