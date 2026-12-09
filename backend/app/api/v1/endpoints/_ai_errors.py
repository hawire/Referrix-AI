"""Shared HTTP exception mapping for AI conversation and extraction endpoints."""

from typing import NoReturn

from fastapi import HTTPException, status

from app.services.ai.base import (
    AINotConfiguredError,
    AIProviderError,
    AIProviderQuotaError,
    AIProviderRateLimitError,
    AIProviderTimeoutError,
)


def raise_ai_provider_http_error(exc: AIProviderError) -> NoReturn:
    """Convert a domain AIProviderError into the appropriate sanitized HTTP response."""
    if isinstance(exc, AINotConfiguredError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    if isinstance(exc, AIProviderTimeoutError):
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        ) from exc
    if isinstance(exc, AIProviderRateLimitError):
        headers = (
            {"Retry-After": str(exc.retry_after_seconds)}
            if exc.retry_after_seconds
            else None
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers=headers,
        ) from exc
    if isinstance(exc, AIProviderQuotaError):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=str(exc),
    ) from exc
