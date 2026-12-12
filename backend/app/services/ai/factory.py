"""Factory resolving the configured AI provider adapter without leaking secrets."""

import httpx

from app.core.config import ALLOWED_AI_PROVIDERS, Settings, get_settings
from app.services.ai.base import AINotConfiguredError, AIProviderClient, AIProviderStatus
from app.services.ai.gemini_provider import GeminiProvider
from app.services.ai.openai_provider import OpenAIChatProvider


def _build_provider_status(
    *,
    provider: str,
    model: str,
    issue: str | None,
) -> AIProviderStatus:
    if issue is None:
        return AIProviderStatus(
            provider=provider,
            model=model,
            available=True,
            status="configured",
            message=(
                f"Backend AI provider '{provider}' "
                f"(model '{model}') is configured."
            ),
        )

    return AIProviderStatus(
        provider=provider,
        model=model or "unconfigured",
        available=False,
        status="not_configured",
        message=issue,
    )


def _instantiate_provider(
    *,
    provider: str,
    api_key: str,
    model: str,
    base_url: str,
    timeout_seconds: float,
    transport: httpx.BaseTransport | None = None,
) -> AIProviderClient:
    if provider == "gemini":
        return GeminiProvider(
            provider_name=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
    if provider in ALLOWED_AI_PROVIDERS:
        return OpenAIChatProvider(
            provider_name=provider,
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            transport=transport,
        )
    raise AINotConfiguredError(f"Unsupported AI provider '{provider}'.")


def get_ai_provider_status(settings: Settings | None = None) -> AIProviderStatus:
    """Inspect backend chat AI configuration and return safe non-secret readiness status."""
    cfg = settings or get_settings()
    return _build_provider_status(
        provider=cfg.effective_ai_provider,
        model=cfg.effective_ai_model,
        issue=cfg.ai_configuration_issue,
    )


def get_extraction_provider_status(settings: Settings | None = None) -> AIProviderStatus:
    """Inspect Phase 7 extraction AI configuration unified on backend OpenAI credentials."""
    cfg = settings or get_settings()
    return _build_provider_status(
        provider=cfg.effective_extraction_provider,
        model=cfg.effective_extraction_model,
        issue=cfg.extraction_ai_configuration_issue,
    )


def create_ai_provider(
    settings: Settings | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AIProviderClient:
    """Instantiate the configured backend chat AI provider client or fail closed if invalid."""
    cfg = settings or get_settings()
    issue = cfg.ai_configuration_issue
    if issue is not None:
        raise AINotConfiguredError(issue)

    api_key = cfg.effective_ai_api_key
    assert api_key is not None
    return _instantiate_provider(
        provider=cfg.effective_ai_provider,
        api_key=api_key,
        model=cfg.effective_ai_model,
        base_url=cfg.effective_ai_base_url,
        timeout_seconds=cfg.AI_TIMEOUT_SECONDS,
        transport=transport,
    )


def create_extraction_provider(
    settings: Settings | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AIProviderClient:
    """Instantiate Phase 7 referral extraction provider using backend OpenAI credentials."""
    cfg = settings or get_settings()
    issue = cfg.extraction_ai_configuration_issue
    if issue is not None:
        raise AINotConfiguredError(issue)

    api_key = cfg.effective_extraction_api_key
    assert api_key is not None
    return _instantiate_provider(
        provider=cfg.effective_extraction_provider,
        api_key=api_key,
        model=cfg.effective_extraction_model,
        base_url=cfg.effective_extraction_base_url,
        timeout_seconds=cfg.AI_TIMEOUT_SECONDS,
        transport=transport,
    )
