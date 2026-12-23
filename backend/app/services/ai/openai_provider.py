"""OpenAI and OpenAI-compatible HTTP chat completions provider using httpx."""

from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.services.ai._http import post_provider_json
from app.services.ai.base import (
    AICompletionRequest,
    AICompletionResponse,
    AIProviderClient,
    AIProviderResponseError,
    AIProviderUpstreamError,
    AIStructuredCompletionRequest,
    AIStructuredCompletionResponse,
    AITokenUsage,
    parse_strict_json_object,
)


class _OpenAIMessagePayload(BaseModel):
    role: str | None = None
    content: str | None = None
    refusal: str | None = None


class _OpenAIChoicePayload(BaseModel):
    index: int = 0
    message: _OpenAIMessagePayload
    finish_reason: str | None = None


class _OpenAIUsagePayload(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class _OpenAIChatResponsePayload(BaseModel):
    id: str | None = None
    model: str | None = None
    choices: list[_OpenAIChoicePayload]
    usage: _OpenAIUsagePayload | None = None


class OpenAIChatProvider(AIProviderClient):
    """Server-side client calling OpenAI-compatible Chat Completions over HTTPS."""

    def __init__(
        self,
        *,
        provider_name: str,
        api_key: str,
        model: str,
        base_url: str,
        timeout_seconds: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = model
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _post_chat_completions(
        self,
        body: dict[str, Any],
        target_model: str,
    ) -> AICompletionResponse:
        """Execute a chat completions HTTP POST with timeouts, status checks, and schema parsing."""
        endpoint = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        raw_json = post_provider_json(
            endpoint=endpoint,
            headers=headers,
            body=body,
            timeout_seconds=self._timeout_seconds,
            api_key=self._api_key,
            transport=self._transport,
        )

        try:
            parsed = _OpenAIChatResponsePayload.model_validate(raw_json)
        except ValidationError as exc:
            raise AIProviderResponseError(
                "The AI provider response failed structural validation."
            ) from exc

        if not parsed.choices:
            raise AIProviderResponseError("The AI provider returned no completion choices.")

        first = parsed.choices[0]
        if first.message.refusal:
            raise AIProviderResponseError(
                "The AI provider declined to answer due to safety policy constraints."
            )

        content = (first.message.content or "").strip()
        if not content:
            raise AIProviderResponseError("The AI provider returned an empty assistant message.")

        usage = (
            AITokenUsage(
                prompt_tokens=parsed.usage.prompt_tokens,
                completion_tokens=parsed.usage.completion_tokens,
                total_tokens=parsed.usage.total_tokens,
            )
            if parsed.usage is not None
            else None
        )

        return AICompletionResponse(
            content=content,
            provider_name=self.provider_name,
            model_name=(parsed.model or target_model).strip(),
            finish_reason=first.finish_reason,
            usage=usage,
            response_id=parsed.id,
        )

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        """Send a bounded chat completion request with explicit timeouts and response validation."""
        if request.tools or any(turn.role == "tool" or turn.tool_calls for turn in request.messages):
            raise AIProviderResponseError(
                "Tool calling is currently supported only when Gemini is the active AI provider."
            )
        target_model = (request.model or self.model_name).strip()
        body = {
            "model": target_model,
            "messages": [{"role": turn.role, "content": turn.content} for turn in request.messages],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }
        return self._post_chat_completions(body, target_model)

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        """Invoke OpenAI json_schema structured outputs with safe validated JSON fallbacks."""
        target_model = (request.model or self.model_name).strip()
        base_body: dict[str, Any] = {
            "model": target_model,
            "messages": [{"role": turn.role, "content": turn.content} for turn in request.messages],
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }

        structured_mode: str = "json_schema"
        schema_body = {
            **base_body,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "strict": False,
                    "schema": request.json_schema,
                },
            },
        }
        try:
            completion = self._post_chat_completions(schema_body, target_model)
        except AIProviderUpstreamError as exc:
            err_lower = str(exc).lower()
            if "http 400" in err_lower and ("response_format" in err_lower or "json_schema" in err_lower):
                structured_mode = "json_object_fallback"
                fallback_body = {**base_body, "response_format": {"type": "json_object"}}
                completion = self._post_chat_completions(fallback_body, target_model)
            else:
                raise

        parsed_obj = parse_strict_json_object(completion.content)
        return AIStructuredCompletionResponse(
            parsed_payload=parsed_obj,
            provider_name=completion.provider_name,
            model_name=completion.model_name,
            finish_reason=completion.finish_reason,
            usage=completion.usage,
            response_id=completion.response_id,
            structured_mode=structured_mode,  # type: ignore[arg-type]
        )
