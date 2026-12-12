"""Google Gemini REST API (generateContent) provider using httpx."""

import json
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.services.ai._http import post_provider_json
from app.services.ai.base import (
    AIChatTurn,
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

_BLOCKED_FINISH_REASONS = frozenset(
    {
        "SAFETY",
        "RECITATION",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
    }
)


class _GeminiPartPayload(BaseModel):
    text: str | None = None
    thought: bool | None = None


class _GeminiContentPayload(BaseModel):
    role: str | None = None
    parts: list[_GeminiPartPayload] = Field(default_factory=list)


class _GeminiCandidatePayload(BaseModel):
    content: _GeminiContentPayload | None = None
    finishReason: str | None = None
    index: int = 0


class _GeminiPromptFeedbackPayload(BaseModel):
    blockReason: str | None = None


class _GeminiUsageMetadataPayload(BaseModel):
    promptTokenCount: int | None = None
    candidatesTokenCount: int | None = None
    totalTokenCount: int | None = None


class _GeminiGenerateResponsePayload(BaseModel):
    candidates: list[_GeminiCandidatePayload] = Field(default_factory=list)
    promptFeedback: _GeminiPromptFeedbackPayload | None = None
    usageMetadata: _GeminiUsageMetadataPayload | None = None
    modelVersion: str | None = None
    responseId: str | None = None


def _normalize_gemini_model_id(model: str) -> str:
    cleaned = model.strip()
    if cleaned.startswith("models/"):
        return cleaned[len("models/") :]
    return cleaned


_STRIPPED_SCHEMA_KEYS = frozenset(
    {
        "title",
        "default",
        "description",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "minItems",
        "maxItems",
        "pattern",
        "format",
        "additionalProperties",
    }
)


def _simplify_schema_for_gemini(node: Any) -> Any:
    """Strip heavyweight JSON Schema validation facets that can blow up Gemini grammar states."""
    if isinstance(node, list):
        return [_simplify_schema_for_gemini(item) for item in node]
    if isinstance(node, dict):
        return {
            key: _simplify_schema_for_gemini(value)
            for key, value in node.items()
            if key not in _STRIPPED_SCHEMA_KEYS
        }
    return node


def _extract_gemini_schema_error(exc: AIProviderUpstreamError) -> bool:
    err_lower = str(exc).lower()
    return "http 400" in err_lower and (
        "responsejsonschema" in err_lower
        or "response_json_schema" in err_lower
        or "schema" in err_lower
        or "too many states" in err_lower
    )


def _build_gemini_contents(
    messages: list[AIChatTurn],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Convert canonical chat turns into Gemini system_instruction and contents."""
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []

    for turn in messages:
        if turn.role == "system":
            text = turn.content.strip()
            if text:
                system_parts.append(text)
            continue

        gemini_role = "model" if turn.role == "assistant" else "user"
        if contents and contents[-1]["role"] == gemini_role:
            contents[-1]["parts"].append({"text": turn.content})
        else:
            contents.append({"role": gemini_role, "parts": [{"text": turn.content}]})

    system_instruction = (
        {"parts": [{"text": "\n\n".join(system_parts)}]}
        if system_parts
        else None
    )

    if not contents:
        contents = [{"role": "user", "parts": [{"text": "Proceed."}]}]

    return system_instruction, contents


class GeminiProvider(AIProviderClient):
    """Server-side adapter for Google Gemini generateContent REST API over HTTPS."""

    def __init__(
        self,
        *,
        provider_name: str = "gemini",
        api_key: str,
        model: str,
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds: float = 25.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider_name = provider_name
        self.model_name = _normalize_gemini_model_id(model)
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _post_generate_content(
        self,
        body: dict[str, Any],
        target_model: str,
    ) -> AICompletionResponse:
        model_id = _normalize_gemini_model_id(target_model)
        endpoint = f"{self._base_url}/models/{model_id}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        raw_json = post_provider_json(
            endpoint=endpoint,
            headers=headers,
            body=body,
            timeout_seconds=self._timeout_seconds,
            api_key=self._api_key,
            transport=self._transport,
            provider_label="Gemini",
            key_env_hint="GEMINI_API_KEY",
        )

        try:
            parsed = _GeminiGenerateResponsePayload.model_validate(raw_json)
        except ValidationError as exc:
            raise AIProviderResponseError(
                "The Gemini provider response failed structural validation."
            ) from exc

        if parsed.promptFeedback and parsed.promptFeedback.blockReason:
            raise AIProviderResponseError(
                "The AI provider declined to answer due to safety policy constraints."
            )

        if not parsed.candidates:
            raise AIProviderResponseError("The AI provider returned no completion candidates.")

        first = parsed.candidates[0]
        if first.finishReason and first.finishReason.upper() in _BLOCKED_FINISH_REASONS:
            raise AIProviderResponseError(
                "The AI provider declined to answer due to safety policy constraints."
            )

        text_chunks: list[str] = []
        if first.content is not None:
            for part in first.content.parts:
                if part.thought:
                    continue
                if part.text:
                    text_chunks.append(part.text)

        content = "".join(text_chunks).strip()
        if not content:
            raise AIProviderResponseError("The AI provider returned an empty assistant message.")

        usage = None
        if parsed.usageMetadata is not None:
            prompt_toks = parsed.usageMetadata.promptTokenCount
            comp_toks = parsed.usageMetadata.candidatesTokenCount
            total_toks = parsed.usageMetadata.totalTokenCount
            if comp_toks is None and prompt_toks is not None and total_toks is not None:
                comp_toks = max(total_toks - prompt_toks, 0)
            usage = AITokenUsage(
                prompt_tokens=prompt_toks,
                completion_tokens=comp_toks,
                total_tokens=total_toks,
            )

        return AICompletionResponse(
            content=content,
            provider_name=self.provider_name,
            model_name=(parsed.modelVersion or model_id).strip(),
            finish_reason=first.finishReason,
            usage=usage,
            response_id=parsed.responseId,
        )

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        """Send bounded conversation turns to Gemini generateContent."""
        target_model = _normalize_gemini_model_id(request.model or self.model_name)
        system_instruction, contents = _build_gemini_contents(request.messages)
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if system_instruction is not None:
            body["system_instruction"] = system_instruction
        return self._post_generate_content(body, target_model)

    def generate_structured_completion(
        self,
        request: AIStructuredCompletionRequest,
    ) -> AIStructuredCompletionResponse:
        """Invoke Gemini native JSON Schema output with safe schema-guided JSON fallback."""
        target_model = _normalize_gemini_model_id(request.model or self.model_name)
        system_instruction, contents = _build_gemini_contents(request.messages)
        compact_schema = _simplify_schema_for_gemini(request.json_schema)
        base_gen_cfg: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
            "responseMimeType": "application/json",
        }
        schema_body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                **base_gen_cfg,
                "responseJsonSchema": compact_schema,
            },
        }
        if system_instruction is not None:
            schema_body["system_instruction"] = system_instruction

        structured_mode: str = "json_schema"
        try:
            completion = self._post_generate_content(schema_body, target_model)
        except AIProviderUpstreamError as exc:
            if _extract_gemini_schema_error(exc):
                structured_mode = "json_object_fallback"
                schema_text = json.dumps(compact_schema, separators=(",", ":"))
                schema_guide = (
                    f"Output ONLY a valid, compact JSON object matching schema '{request.schema_name}'. "
                    "To stay concise and avoid truncation, omit keys/fields whose value is null and not conflicting, "
                    "and omit empty arrays or false default flags; only include populated or conflicting fields.\n"
                    f"Schema:\n{schema_text}"
                )
                fallback_system = (
                    {
                        "parts": [
                            *system_instruction["parts"],
                            {"text": schema_guide},
                        ]
                    }
                    if system_instruction is not None
                    else {"parts": [{"text": schema_guide}]}
                )
                fallback_body: dict[str, Any] = {
                    "contents": contents,
                    "system_instruction": fallback_system,
                    "generationConfig": {
                        **base_gen_cfg,
                        "maxOutputTokens": min(max(request.max_tokens, 3072), 4096),
                    },
                }
                completion = self._post_generate_content(fallback_body, target_model)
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
