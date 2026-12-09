"""Pydantic request and response schemas for AI conversations and persistent memory."""

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import ConversationStatus, MessageRole
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse


class AIProviderStatusResponse(BaseModel):
    """Non-sensitive AI readiness metadata exposed to authenticated liaisons."""

    provider: str
    model: str
    available: bool
    status: Literal["configured", "not_configured"]
    message: str


class ConversationMemoryResponse(BaseModel):
    """Persisted rolling memory summary and context watermark for a conversation."""

    model_config = ConfigDict(from_attributes=True)

    summary_text: str | None = None
    summarized_until_sequence: int
    summarized_message_count: int
    memory_token_estimate: int
    model_name: str | None = None
    updated_at: datetime


class ConversationSummaryResponse(BaseModel):
    """Authorized AI conversation summary scoped to a liaison and hospital."""

    id: uuid.UUID
    hospital_id: uuid.UUID
    hospital: HospitalSummary | None = None
    liaison_user_id: uuid.UUID
    title: str
    status: ConversationStatus
    last_message_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    has_memory_summary: bool = False
    referral_draft_id: uuid.UUID | None = None


class ConversationMessageResponse(BaseModel):
    """Single persisted message turn returned to the chat client."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    sender_user_id: uuid.UUID | None = None
    role: MessageRole
    sequence_number: int
    content: str
    model_name: str | None = None
    token_usage: dict[str, Any] | None = None
    structured_payload: dict[str, Any] | None = None
    created_at: datetime


class ConversationListResponse(BaseModel):
    """Paginated conversation history list with active hospital scope and AI readiness."""

    items: list[ConversationSummaryResponse]
    total: int
    limit: int
    offset: int
    has_more: bool
    selected_hospital: HospitalSummary
    active_assignments: list[LiaisonAssignmentResponse]
    ai_status: AIProviderStatusResponse


class ConversationDetailResponse(BaseModel):
    """Conversation metadata, paginated message transcript, and memory summary state."""

    conversation: ConversationSummaryResponse
    messages: list[ConversationMessageResponse]
    messages_total: int
    messages_limit: int
    messages_offset: int
    messages_has_more: bool
    memory: ConversationMemoryResponse | None = None
    ai_status: AIProviderStatusResponse


class ConversationCreateRequest(BaseModel):
    """Create a new AI conversation scoped to an authorized active hospital."""

    hospital_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=255)


class ConversationUpdateRequest(BaseModel):
    """Update conversation metadata (title)."""

    title: str = Field(min_length=1, max_length=255)


class SendMessageRequest(BaseModel):
    """Send a user message turn within an authorized conversation."""

    content: str = Field(min_length=1, max_length=4000)


class SendMessageResponse(BaseModel):
    """Confirmed user & AI assistant message turn plus updated conversation and memory."""

    conversation: ConversationSummaryResponse
    user_message: ConversationMessageResponse
    assistant_message: ConversationMessageResponse
    memory: ConversationMemoryResponse | None = None
    context_messages_used: int
    context_summary_applied: bool
