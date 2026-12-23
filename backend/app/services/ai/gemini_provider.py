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
    AIToolCall,
    AIToolDeclaration,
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

_MALFORMED_TOOL_FINISH_REASONS = frozenset(
    {
        "MALFORMED_FUNCTION_CALL",
        "UNEXPECTED_TOOL_CALL",
    }
)


class _GeminiFunctionCallPayload(BaseModel):
    id: str | None = None
    name: str | None = None
    args: Any = None


class _GeminiPartPayload(BaseModel):
    text: str | None = None
    thought: bool | None = None
    functionCall: _GeminiFunctionCallPayload | None = None
    thoughtSignature: str | None = None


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


_STRIPPED_TOOL_PARAM_KEYS = frozenset(
    {
        "title",
        "default",
        "additionalProperties",
        "$defs",
        "definitions",
        "$schema",
    }
)


def _format_gemini_tool_schema_node(
    node: Any,
    defs: dict[str, Any],
    seen_refs: frozenset[str],
) -> Any:
    if isinstance(node, list):
        return [_format_gemini_tool_schema_node(item, defs, seen_refs) for item in node]
    if not isinstance(node, dict):
        return node

    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        ref_name = ref.split("/")[-1]
        if ref_name in defs and ref_name not in seen_refs:
            resolved = _format_gemini_tool_schema_node(
                defs[ref_name], defs, seen_refs | {ref_name}
            )
            if isinstance(resolved, dict):
                merged = dict(resolved)
                if isinstance(node.get("description"), str) and "description" not in merged:
                    merged["description"] = node["description"]
                return merged
            return resolved

    for union_key in ("anyOf", "oneOf"):
        variants = node.get(union_key)
        if isinstance(variants, list):
            non_null = [
                v
                for v in variants
                if not (isinstance(v, dict) and v.get("type") == "null")
            ]
            has_null = len(non_null) < len(variants)
            if len(non_null) == 1:
                formatted = _format_gemini_tool_schema_node(non_null[0], defs, seen_refs)
                if isinstance(formatted, dict):
                    merged = dict(formatted)
                    if has_null:
                        merged["nullable"] = True
                    if isinstance(node.get("description"), str) and "description" not in merged:
                        merged["description"] = node["description"]
                    return merged

    result: dict[str, Any] = {}
    for key, value in node.items():
        if key in _STRIPPED_TOOL_PARAM_KEYS:
            continue
        result[key] = _format_gemini_tool_schema_node(value, defs, seen_refs)
    return result


def _format_gemini_tool_declaration(tool: AIToolDeclaration) -> dict[str, Any]:
    raw_params = tool.parameters if isinstance(tool.parameters, dict) else {"type": "object"}
    defs: dict[str, Any] = {}
    for defs_key in ("$defs", "definitions"):
        candidate = raw_params.get(defs_key)
        if isinstance(candidate, dict):
            defs.update(candidate)
    parameters = _format_gemini_tool_schema_node(raw_params, defs, frozenset())
    if not isinstance(parameters, dict) or not parameters.get("type"):
        parameters = {"type": "object", **(parameters if isinstance(parameters, dict) else {})}
    return {
        "name": tool.name,
        "description": tool.description,
        "parameters": parameters,
    }


def _build_gemini_contents(
    messages: list[AIChatTurn],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """Convert canonical chat and tool turns into Gemini system_instruction and contents."""
    system_parts: list[str] = []
    contents: list[dict[str, Any]] = []

    for turn in messages:
        if turn.role == "system":
            text = turn.content.strip()
            if text:
                system_parts.append(text)
            continue

        turn_parts: list[dict[str, Any]] = []
        if turn.role == "assistant":
            gemini_role = "model"
            if (turn.content or "").strip():
                turn_parts.append({"text": turn.content})
            for tool_call in turn.tool_calls:
                fc_payload: dict[str, Any] = {
                    "name": tool_call.name,
                    "args": tool_call.arguments,
                }
                if tool_call.provider_call_id:
                    fc_payload["id"] = tool_call.provider_call_id
                part_payload: dict[str, Any] = {"functionCall": fc_payload}
                if tool_call.thought_signature:
                    part_payload["thoughtSignature"] = tool_call.thought_signature
                turn_parts.append(part_payload)
        elif turn.role == "tool":
            gemini_role = "user"
            for tool_result in turn.tool_results:
                fr_payload: dict[str, Any] = {
                    "name": tool_result.name,
                    "response": tool_result.response,
                }
                if tool_result.provider_call_id:
                    fr_payload["id"] = tool_result.provider_call_id
                turn_parts.append({"functionResponse": fr_payload})
        else:
            gemini_role = "user"
            turn_parts.append({"text": turn.content})

        if not turn_parts:
            continue

        if contents and contents[-1]["role"] == gemini_role:
            contents[-1]["parts"].extend(turn_parts)
        else:
            contents.append({"role": gemini_role, "parts": turn_parts})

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

    supports_tool_calling: bool = True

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
        *,
        timeout_seconds: float | None = None,
    ) -> AICompletionResponse:
        model_id = _normalize_gemini_model_id(target_model)
        endpoint = f"{self._base_url}/models/{model_id}:generateContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        effective_timeout = (
            min(self._timeout_seconds, timeout_seconds)
            if timeout_seconds is not None
            else self._timeout_seconds
        )
        raw_json = post_provider_json(
            endpoint=endpoint,
            headers=headers,
            body=body,
            timeout_seconds=effective_timeout,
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
        if first.finishReason:
            upper_finish = first.finishReason.upper()
            if upper_finish in _BLOCKED_FINISH_REASONS:
                raise AIProviderResponseError(
                    "The AI provider declined to answer due to safety policy constraints."
                )
            if upper_finish in _MALFORMED_TOOL_FINISH_REASONS:
                raise AIProviderResponseError(
                    "The AI provider returned a malformed tool call."
                )

        text_chunks: list[str] = []
        tool_calls: list[AIToolCall] = []
        seen_provider_ids: set[str] = set()
        if first.content is not None:
            for part in first.content.parts:
                if part.thought:
                    continue
                if part.functionCall is not None:
                    fc_name = (part.functionCall.name or "").strip()
                    if not fc_name:
                        raise AIProviderResponseError(
                            "The Gemini provider returned a function call without a tool name."
                        )
                    raw_args = part.functionCall.args
                    if raw_args is None:
                        parsed_args: dict[str, Any] = {}
                    elif isinstance(raw_args, dict):
                        parsed_args = raw_args
                    else:
                        raise AIProviderResponseError(
                            "The Gemini provider returned malformed function call arguments."
                        )
                    raw_provider_id = (part.functionCall.id or "").strip() or None
                    unique_provider_id = (
                        raw_provider_id
                        if raw_provider_id and raw_provider_id not in seen_provider_ids
                        else None
                    )
                    if unique_provider_id:
                        seen_provider_ids.add(unique_provider_id)
                    local_id = unique_provider_id or f"gemini_call_{len(tool_calls) + 1}"
                    try:
                        tool_calls.append(
                            AIToolCall(
                                id=local_id,
                                provider_call_id=unique_provider_id,
                                name=fc_name,
                                arguments=parsed_args,
                                thought_signature=part.thoughtSignature,
                            )
                        )
                    except ValidationError as exc:
                        raise AIProviderResponseError(
                            "The Gemini provider returned a malformed function call payload."
                        ) from exc
                    continue
                if part.text:
                    text_chunks.append(part.text)

        content = "".join(text_chunks).strip()
        if not content and not tool_calls:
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
            tool_calls=tool_calls,
            provider_name=self.provider_name,
            model_name=(parsed.modelVersion or model_id).strip(),
            finish_reason=first.finishReason,
            usage=usage,
            response_id=parsed.responseId,
        )

    def generate_chat_completion(self, request: AICompletionRequest) -> AICompletionResponse:
        """Send bounded conversation turns and optional tool declarations to Gemini generateContent."""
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
        if request.tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        _format_gemini_tool_declaration(tool) for tool in request.tools
                    ]
                }
            ]
            if request.tool_mode:
                body["toolConfig"] = {
                    "functionCallingConfig": {"mode": request.tool_mode.upper()}
                }
        return self._post_generate_content(
            body,
            target_model,
            timeout_seconds=request.timeout_seconds,
        )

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
