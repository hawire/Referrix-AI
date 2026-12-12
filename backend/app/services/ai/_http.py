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
    provider_label: str = "OpenAI",
    key_env_hint: str = "OPENAI_API_KEY",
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
            "%s HTTP timeout endpoint=%s timeout_seconds=%s",
            provider_label,
            endpoint,
            timeout_seconds,
        )
        raise AIProviderTimeoutError(
            "The AI provider timed out before completing a response. Please retry your request."
        ) from exc
    except httpx.HTTPError as exc:
        sanitized = sanitize_provider_error_text(str(exc), (api_key,))
        logger.warning(
            "%s HTTP connectivity error endpoint=%s exc_type=%s detail=%s",
            provider_label,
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
        lowered_err = f"{error_type or ''} {error_code or ''} {sanitized_msg}".lower()

        if response.status_code in {401, 403} or (
            response.status_code == 400
            and ("api key not valid" in lowered_err or "api_key_invalid" in lowered_err)
        ):
            logger.error(
                "%s authentication failed status=%s error_type=%s error_code=%s endpoint=%s",
                provider_label,
                response.status_code,
                error_type or "unknown",
                error_code or "unknown",
                endpoint,
            )
            raise AIProviderAuthenticationError(
                f"AI provider authentication failed ({meta_label}). Verify {key_env_hint} in backend/.env."
            )

        if response.status_code == 429:
            if (
                "insufficient_quota" in lowered_err
                or "exceeded your current quota" in lowered_err
                or "billing" in lowered_err
            ):
                logger.error(
                    "%s quota exceeded status=429 error_type=%s error_code=%s endpoint=%s",
                    provider_label,
                    error_type or "unknown",
                    error_code or "unknown",
                    endpoint,
                )
                raise AIProviderQuotaError(
                    f"AI provider quota or billing limit exceeded ({meta_label}). Check {provider_label} account credits."
                )

            retry_after = parse_retry_after_seconds(response.headers.get("Retry-After"))
            logger.warning(
                "%s rate limit status=429 error_type=%s error_code=%s retry_after=%s endpoint=%s",
                provider_label,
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

        if response.status_code == 404 or error_code in {"model_not_found", "NOT_FOUND"}:
            logger.error(
                "%s model or endpoint error status=%s error_type=%s error_code=%s endpoint=%s",
                provider_label,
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
            "%s HTTP error status=%s error_type=%s error_code=%s endpoint=%s reason=%s",
            provider_label,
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
        logger.warning("%s HTTP invalid JSON body endpoint=%s", provider_label, endpoint)
        raise AIProviderResponseError(
            "The AI provider returned non-JSON response content."
        ) from exc

    if not isinstance(loaded, dict):
        logger.warning("%s HTTP non-object JSON body endpoint=%s", provider_label, endpoint)
        raise AIProviderResponseError(
            "The AI provider response must be a JSON object."
        )
    return loaded
