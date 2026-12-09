"""Shared bounded HTTP execution and safe error handling for AI provider adapters."""

import logging
from typing import Any

import httpx

from app.services.ai.base import (
    AIProviderAuthenticationError,
    AIProviderContextLimitError,
    AIProviderModelError,
    AIProviderQuotaError,
    AIProviderRateLimitError,
    AIProviderResponseError,
    AIProviderTimeoutError,
    AIProviderUpstreamError,
    parse_retry_after_seconds,
    sanitize_provider_error_text,
)

logger = logging.getLogger(__name__)

_CONTEXT_LIMIT_MARKERS = (
    "context_length_exceeded",
    "maximum context length",
    "too many tokens",
    "exceeds the maximum number of tokens",
    "input token count",
    "request payload size exceeds",
)


def extract_http_error_details(response: httpx.Response) -> tuple[str | None, str | None, str]:
    """Extract vendor error type, code/status, and message safely from HTTP error payloads."""
    try:
        data = response.json()
    except ValueError:
        return None, None, response.text[:300]

    if isinstance(data, dict) and isinstance(data.get("error"), dict):
        err = data["error"]
        raw_type = err.get("type")
        raw_code = err.get("status") if err.get("code") is None else err.get("code")
        return (
            str(raw_type) if raw_type is not None else None,
            str(raw_code) if raw_code is not None else None,
            str(err.get("message") or ""),
        )
    return None, None, str(data)[:300]


def post_provider_json(
    *,
    endpoint: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_seconds: float,
    api_key: str,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """POST JSON payload to an AI provider endpoint with uniform timeouts, safe logging, and redaction."""
    timeout = httpx.Timeout(
        connect=min(10.0, timeout_seconds),
        read=timeout_seconds,
        write=min(10.0, timeout_seconds),
        pool=min(10.0, timeout_seconds),
    )

    try:
        with httpx.Client(timeout=timeout, transport=transport) as client:
            response = client.post(endpoint, headers=headers, json=body)
    except httpx.TimeoutException as exc:
        logger.warning(
            "OpenAI HTTP timeout endpoint=%s timeout_seconds=%s",
            endpoint,
            timeout_seconds,
        )
        raise AIProviderTimeoutError(
            "The AI provider timed out before completing a response. Please retry your request."
        ) from exc
    except httpx.HTTPError as exc:
        sanitized = sanitize_provider_error_text(str(exc), (api_key,))
        logger.warning(
            "OpenAI HTTP connectivity error endpoint=%s exc_type=%s detail=%s",
            endpoint,
            exc.__class__.__name__,
            sanitized or "network error",
        )
        raise AIProviderUpstreamError(
            f"Unable to reach the AI provider service ({sanitized or 'network error'})."
        ) from exc

    if response.status_code >= 400:
        error_type, error_code, raw_message = extract_http_error_details(response)
        sanitized_msg = sanitize_provider_error_text(raw_message, (api_key,))
        meta_parts = [
            f"HTTP {response.status_code}",
            *( [f"type={error_type}"] if error_type else [] ),
            *( [f"code={error_code}"] if error_code else [] ),
        ]
        meta_label = ", ".join(meta_parts)

        if response.status_code in {401, 403}:
            logger.error(
                "OpenAI authentication failed status=%s error_type=%s error_code=%s endpoint=%s",
                response.status_code,
                error_type or "unknown",
                error_code or "unknown",
                endpoint,
            )
            raise AIProviderAuthenticationError(
                f"AI provider authentication failed ({meta_label}). Verify OPENAI_API_KEY in backend/.env."
            )

        if response.status_code == 429:
            lowered_429 = f"{error_type or ''} {error_code or ''} {sanitized_msg}".lower()
            if "insufficient_quota" in lowered_429 or "exceeded your current quota" in lowered_429:
                logger.error(
                    "OpenAI quota exceeded status=429 error_type=%s error_code=%s endpoint=%s",
                    error_type or "unknown",
                    error_code or "unknown",
                    endpoint,
                )
                raise AIProviderQuotaError(
                    f"AI provider quota or billing limit exceeded ({meta_label}). Check OpenAI account credits."
                )

            retry_after = parse_retry_after_seconds(response.headers.get("Retry-After"))
            logger.warning(
                "OpenAI rate limit status=429 error_type=%s error_code=%s retry_after=%s endpoint=%s",
                error_type or "unknown",
                error_code or "unknown",
                retry_after,
                endpoint,
            )
            detail = f"The AI provider rate limit was reached ({meta_label}). Please wait briefly and retry."
            if retry_after:
                detail = (
                    f"The AI provider rate limit was reached ({meta_label}). "
                    f"Retry after ~{retry_after} seconds."
                )
            raise AIProviderRateLimitError(detail, retry_after_seconds=retry_after)

        if response.status_code == 404 or error_code == "model_not_found":
            logger.error(
                "OpenAI model or endpoint error status=%s error_type=%s error_code=%s endpoint=%s",
                response.status_code,
                error_type or "unknown",
                error_code or "unknown",
                endpoint,
            )
            raise AIProviderModelError(
                f"AI provider model or endpoint error ({meta_label}): "
                f"{sanitized_msg or 'model not found or inaccessible'}."
            )

        lowered = f"{error_code or ''} {sanitized_msg}".lower()
        logger.warning(
            "OpenAI HTTP error status=%s error_type=%s error_code=%s endpoint=%s reason=%s",
            response.status_code,
            error_type or "unknown",
            error_code or "unknown",
            endpoint,
            sanitized_msg or "upstream error",
        )
        if response.status_code == 400 and any(
            marker in lowered for marker in _CONTEXT_LIMIT_MARKERS
        ):
            raise AIProviderContextLimitError(
                "Conversation context exceeded model token limit."
            )
        raise AIProviderUpstreamError(
            f"AI provider returned {meta_label}: {sanitized_msg or 'upstream error'}."
        )

    try:
        loaded = response.json()
    except ValueError as exc:
        logger.warning("OpenAI HTTP invalid JSON body endpoint=%s", endpoint)
        raise AIProviderResponseError(
            "The AI provider returned non-JSON response content."
        ) from exc

    if not isinstance(loaded, dict):
        logger.warning("OpenAI HTTP non-object JSON body endpoint=%s", endpoint)
        raise AIProviderResponseError(
            "The AI provider response must be a JSON object."
        )
    return loaded
