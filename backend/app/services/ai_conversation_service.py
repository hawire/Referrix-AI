"""Business logic for persistent AI conversations, ownership isolation, and safety auditing."""

from datetime import datetime, timezone
import time
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.models.conversation import Conversation, ConversationMemory, ConversationMessage
from app.models.enums import ConversationStatus, LiaisonRole, MessageRole
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.ai import (
    AIProviderStatusResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationMemoryResponse,
    ConversationMessageResponse,
    ConversationSummaryResponse,
    ConversationUpdateRequest,
    SendMessageResponse,
)
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse
from app.services.ai.base import (
    AICompletionRequest,
    AIProviderClient,
    AIProviderContextLimitError,
    AIProviderError,
)
from app.services.ai.db_tools import build_database_tool_registry
from app.services.ai.factory import create_ai_provider, get_ai_provider_status
from app.services.ai.privacy import detect_suspected_identifying_categories
from app.services.ai.sources import build_assistant_source_attribution
from app.services.ai.tools import (
    AIToolExecutionContext,
    AIToolRegistry,
    run_tool_calling_completion,
)
from app.services.ai_memory_service import (
    MAX_USER_MESSAGE_CHARS,
    assemble_context_window,
    persist_conversation_memory_state,
    sanitize_user_message_text,
)
from app.services.audit_service import record_audit_log
from app.services.hospital_scope_service import (
    LiaisonScopeForbiddenError,
    expected_liaison_role_for_user,
    list_active_role_assignments,
    resolve_authorized_hospital_scope,
)

DEFAULT_REFERRING_TITLE = "New Patient Referral Conversation"
DEFAULT_RECEIVING_TITLE = "Receiving Intake Consultation"


class ConversationNotFoundError(Exception):
    """Raised when the requested conversation ID does not exist."""


class ConversationAccessDeniedError(Exception):
    """Raised when a caller attempts to access another user's or unauthorized hospital's thread."""


class ConversationArchivedError(Exception):
    """Raised when attempting to send messages to an archived conversation."""


class ConversationValidationError(Exception):
    """Raised when conversation title or message content fails input validation."""


def _default_title_for_role(role: LiaisonRole) -> str:
    if role == LiaisonRole.REFERRING:
        return DEFAULT_REFERRING_TITLE
    return DEFAULT_RECEIVING_TITLE


def _normalize_title(raw_title: str) -> str:
    cleaned, _ = sanitize_user_message_text(raw_title)
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        raise ConversationValidationError("Conversation title cannot be empty.")
    return cleaned[:255]


def _auto_title_from_prompt(content: str) -> str:
    single_line = " ".join(content.split())
    if len(single_line) <= 68:
        return single_line
    return f"{single_line[:65].rstrip()}..."


def _serialize_conversation_summary(
    conversation: Conversation,
    *,
    message_count: int,
    has_memory_summary: bool,
) -> ConversationSummaryResponse:
    draft = getattr(conversation, "referral_draft", None)
    return ConversationSummaryResponse(
        id=conversation.id,
        hospital_id=conversation.hospital_id,
        hospital=(
            HospitalSummary.model_validate(conversation.hospital)
            if conversation.hospital is not None
            else None
        ),
        liaison_user_id=conversation.liaison_user_id,
        title=conversation.title,
        status=conversation.status,
        last_message_at=conversation.last_message_at,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=message_count,
        has_memory_summary=has_memory_summary,
        referral_draft_id=draft.id if draft is not None else None,
    )


def _load_owned_authorized_conversation(
    session: Session,
    *,
    user: User,
    conversation_id: uuid.UUID,
) -> tuple[Conversation, LiaisonRole, list[HospitalLiaisonAssignment]]:
    try:
        required_role = expected_liaison_role_for_user(user)
        active_assignments = list_active_role_assignments(
            session,
            user=user,
            required_role=required_role,
        )
    except LiaisonScopeForbiddenError as exc:
        raise ConversationAccessDeniedError(str(exc)) from exc

    if not active_assignments:
        raise ConversationAccessDeniedError(
            "Access denied: no active hospital assignment is configured for your account."
        )

    conversation = session.scalar(
        select(Conversation)
        .options(
            selectinload(Conversation.hospital),
            selectinload(Conversation.memory),
            selectinload(Conversation.referral_draft),
        )
        .where(Conversation.id == conversation_id)
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")

    if conversation.liaison_user_id != user.id:
        raise ConversationAccessDeniedError(
            "Access denied: you can only access your own conversations."
        )

    active_hospital_ids = {a.hospital_id for a in active_assignments}
    if conversation.hospital_id not in active_hospital_ids:
        raise ConversationAccessDeniedError(
            "Access denied: your hospital assignment for this conversation is no longer active."
        )

    return conversation, required_role, active_assignments


def _count_visible_messages(session: Session, conversation_id: uuid.UUID) -> int:
    return int(
        session.scalar(
            select(func.count(ConversationMessage.id)).where(
                ConversationMessage.conversation_id == conversation_id,
                ConversationMessage.role.in_([MessageRole.USER, MessageRole.ASSISTANT]),
            )
        )
        or 0
    )


def create_conversation(
    session: Session,
    *,
    user: User,
    payload: ConversationCreateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ConversationSummaryResponse:
    """Create a new AI conversation strictly scoped to the caller and an active hospital."""
    try:
        required_role = expected_liaison_role_for_user(user)
        selected_hospital, _ = resolve_authorized_hospital_scope(
            session,
            user=user,
            required_role=required_role,
            requested_hospital_id=payload.hospital_id,
        )
    except LiaisonScopeForbiddenError as exc:
        raise ConversationAccessDeniedError(str(exc)) from exc

    title = (
        _normalize_title(payload.title)
        if payload.title is not None
        else _default_title_for_role(required_role)
    )

    conversation = Conversation(
        hospital_id=selected_hospital.id,
        liaison_user_id=user.id,
        title=title,
        status=ConversationStatus.ACTIVE,
        last_message_at=None,
    )
    session.add(conversation)
    session.flush()
    conversation.hospital = selected_hospital

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=selected_hospital.id,
        action="AI_CONVERSATION_CREATED",
        resource_type="conversation",
        resource_id=str(conversation.id),
        details={"liaison_role": required_role.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(conversation)
    conversation.hospital = selected_hospital

    return _serialize_conversation_summary(
        conversation,
        message_count=0,
        has_memory_summary=False,
    )


def list_conversations(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID | None = None,
    status_filter: ConversationStatus | None = None,
    include_archived: bool = False,
    limit: int = 20,
    offset: int = 0,
    settings: Settings | None = None,
) -> ConversationListResponse:
    """Return paginated conversations owned by user across authorized active hospitals."""
    cfg = settings or get_settings()
    try:
        required_role = expected_liaison_role_for_user(user)
        selected_hospital, active_assignments = resolve_authorized_hospital_scope(
            session,
            user=user,
            required_role=required_role,
            requested_hospital_id=hospital_id,
        )
    except LiaisonScopeForbiddenError as exc:
        raise ConversationAccessDeniedError(str(exc)) from exc

    allowed_hospital_ids = (
        [selected_hospital.id]
        if hospital_id is not None
        else [a.hospital_id for a in active_assignments]
    )

    conditions = [
        Conversation.liaison_user_id == user.id,
        Conversation.hospital_id.in_(allowed_hospital_ids),
    ]
    if status_filter is not None:
        conditions.append(Conversation.status == status_filter)
    elif not include_archived:
        conditions.append(Conversation.status != ConversationStatus.ARCHIVED)

    total = int(session.scalar(select(func.count(Conversation.id)).where(*conditions)) or 0)

    order_key = func.coalesce(Conversation.last_message_at, Conversation.created_at)
    rows = list(
        session.scalars(
            select(Conversation)
            .options(
                selectinload(Conversation.hospital),
                selectinload(Conversation.memory),
                selectinload(Conversation.referral_draft),
            )
            .where(*conditions)
            .order_by(order_key.desc(), Conversation.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )

    msg_counts: dict[uuid.UUID, int] = {}
    if rows:
        conv_ids = [c.id for c in rows]
        count_rows = session.execute(
            select(ConversationMessage.conversation_id, func.count(ConversationMessage.id))
            .where(
                ConversationMessage.conversation_id.in_(conv_ids),
                ConversationMessage.role.in_([MessageRole.USER, MessageRole.ASSISTANT]),
            )
            .group_by(ConversationMessage.conversation_id)
        ).all()
        msg_counts = {conv_id: int(cnt) for conv_id, cnt in count_rows}

    items = [
        _serialize_conversation_summary(
            conv,
            message_count=msg_counts.get(conv.id, 0),
            has_memory_summary=bool(conv.memory and conv.memory.summary_text),
        )
        for conv in rows
    ]

    ai_status = AIProviderStatusResponse.model_validate(get_ai_provider_status(cfg).model_dump())

    return ConversationListResponse(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        has_more=(offset + len(items)) < total,
        selected_hospital=HospitalSummary.model_validate(selected_hospital),
        active_assignments=[LiaisonAssignmentResponse.model_validate(a) for a in active_assignments],
        ai_status=ai_status,
    )


def get_conversation_detail(
    session: Session,
    *,
    user: User,
    conversation_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
    settings: Settings | None = None,
) -> ConversationDetailResponse:
    """Return conversation metadata, paginated chronological message history, and memory state."""
    cfg = settings or get_settings()
    conversation, _, _ = _load_owned_authorized_conversation(
        session,
        user=user,
        conversation_id=conversation_id,
    )

    msg_total = _count_visible_messages(session, conversation.id)

    # Fetch most recent slice when offset=0 cleanly while keeping chronological order,
    # or standard offset pagination ordered newest->oldest reversed for chat rendering.
    msg_rows = list(
        session.scalars(
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.role.in_([MessageRole.USER, MessageRole.ASSISTANT]),
            )
            .order_by(ConversationMessage.sequence_number.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    msg_rows.reverse()

    ai_status = AIProviderStatusResponse.model_validate(get_ai_provider_status(cfg).model_dump())

    return ConversationDetailResponse(
        conversation=_serialize_conversation_summary(
            conversation,
            message_count=msg_total,
            has_memory_summary=bool(conversation.memory and conversation.memory.summary_text),
        ),
        messages=[ConversationMessageResponse.model_validate(m) for m in msg_rows],
        messages_total=msg_total,
        messages_limit=limit,
        messages_offset=offset,
        messages_has_more=(offset + len(msg_rows)) < msg_total,
        memory=(
            ConversationMemoryResponse.model_validate(conversation.memory)
            if conversation.memory is not None
            else None
        ),
        ai_status=ai_status,
    )


def update_conversation(
    session: Session,
    *,
    user: User,
    conversation_id: uuid.UUID,
    payload: ConversationUpdateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ConversationSummaryResponse:
    """Rename an owned, hospital-authorized conversation."""
    conversation, _, _ = _load_owned_authorized_conversation(
        session,
        user=user,
        conversation_id=conversation_id,
    )
    conversation.title = _normalize_title(payload.title)

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=conversation.hospital_id,
        action="AI_CONVERSATION_RENAMED",
        resource_type="conversation",
        resource_id=str(conversation.id),
        details=None,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(conversation)

    return _serialize_conversation_summary(
        conversation,
        message_count=_count_visible_messages(session, conversation.id),
        has_memory_summary=bool(conversation.memory and conversation.memory.summary_text),
    )


def archive_conversation(
    session: Session,
    *,
    user: User,
    conversation_id: uuid.UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> ConversationSummaryResponse:
    """Archive an owned, hospital-authorized conversation without deleting history."""
    conversation, _, _ = _load_owned_authorized_conversation(
        session,
        user=user,
        conversation_id=conversation_id,
    )
    conversation.status = ConversationStatus.ARCHIVED

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=conversation.hospital_id,
        action="AI_CONVERSATION_ARCHIVED",
        resource_type="conversation",
        resource_id=str(conversation.id),
        details=None,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(conversation)

    return _serialize_conversation_summary(
        conversation,
        message_count=_count_visible_messages(session, conversation.id),
        has_memory_summary=bool(conversation.memory and conversation.memory.summary_text),
    )


def _record_ai_failure_audit(
    session: Session,
    *,
    user: User,
    conversation: Conversation,
    error_category: str,
    ip_address: str | None,
    user_agent: str | None,
) -> None:
    """Record a metadata-only failure audit event (no clinical text, no credentials)."""
    session.rollback()
    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=conversation.hospital_id,
        action="AI_RESPONSE_FAILED",
        resource_type="conversation",
        resource_id=str(conversation.id),
        outcome="FAILURE",
        details={"error_category": error_category},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()


def get_default_ai_tool_registry() -> AIToolRegistry:
    """Return the default AI tool registry wired to strictly read-only database tools."""
    return build_database_tool_registry()


def send_message(
    session: Session,
    *,
    user: User,
    conversation_id: uuid.UUID,
    raw_content: str,
    settings: Settings | None = None,
    ai_provider: AIProviderClient | None = None,
    tool_registry: AIToolRegistry | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> SendMessageResponse:
    """Validate ownership/input, build bounded memory context, call AI provider, and persist turn."""
    cfg = settings or get_settings()
    conversation, required_role, active_assignments = _load_owned_authorized_conversation(
        session,
        user=user,
        conversation_id=conversation_id,
    )

    if conversation.status == ConversationStatus.ARCHIVED:
        raise ConversationArchivedError(
            "This conversation is archived. Start a new conversation to continue."
        )

    cleaned_content, injection_flagged = sanitize_user_message_text(raw_content)
    if not cleaned_content:
        raise ConversationValidationError("Message content cannot be empty.")
    if len(cleaned_content) > MAX_USER_MESSAGE_CHARS:
        raise ConversationValidationError(
            f"Message content exceeds the {MAX_USER_MESSAGE_CHARS}-character limit."
        )

    suspected_pii = detect_suspected_identifying_categories(cleaned_content)
    if suspected_pii:
        record_audit_log(
            session,
            actor_user_id=user.id,
            hospital_id=conversation.hospital_id,
            action="AI_PII_MESSAGE_BLOCKED",
            resource_type="conversation",
            resource_id=str(conversation.id),
            outcome="FAILURE",
            details={"detected_categories": suspected_pii},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        session.commit()
        categories_text = ", ".join(suspected_pii)
        raise ConversationValidationError(
            f"Message rejected: suspected direct patient identifying information ({categories_text}) detected. "
            "Do not enter patient names, identification numbers, phone numbers, email addresses, "
            "dates of birth, or street addresses; use non-identifying clinical descriptions instead."
        )

    try:
        provider = ai_provider or create_ai_provider(cfg)
    except AIProviderError as exc:
        _record_ai_failure_audit(
            session,
            user=user,
            conversation=conversation,
            error_category=type(exc).__name__,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        raise

    existing_messages = list(
        session.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conversation.id)
            .order_by(ConversationMessage.sequence_number.asc())
        ).all()
    )
    next_seq = (existing_messages[-1].sequence_number + 1) if existing_messages else 1

    assigned_hospitals = [a.hospital for a in active_assignments if a.hospital is not None]
    context = assemble_context_window(
        conversation=conversation,
        history_messages=existing_messages,
        pending_user_content=cleaned_content,
        hospital=conversation.hospital,
        liaison_role=required_role,
        settings=cfg,
        authorized_hospitals=assigned_hospitals,
    )

    if tool_registry is not None:
        active_registry = tool_registry
    elif getattr(provider, "supports_tool_calling", False):
        active_registry = get_default_ai_tool_registry()
    else:
        active_registry = AIToolRegistry()

    tool_context = AIToolExecutionContext(
        user_id=user.id,
        hospital_id=conversation.hospital_id,
        authorized_hospital_ids=frozenset(a.hospital_id for a in active_assignments),
        conversation_id=conversation.id,
        db=session,
        user=user,
        secrets_to_redact=(
            cfg.GEMINI_API_KEY,
            cfg.OPENAI_API_KEY,
            cfg.AI_API_KEY,
            cfg.JWT_SECRET_KEY,
            cfg.DATABASE_URL,
        ),
    )

    completion_request = AICompletionRequest(
        messages=context.turns,
        model=provider.model_name,
        max_tokens=cfg.AI_MAX_OUTPUT_TOKENS,
        temperature=cfg.AI_TEMPERATURE,
    )

    total_time_budget = min(max(cfg.AI_TIMEOUT_SECONDS * 2.0, 30.0), 120.0)
    shared_deadline = time.monotonic() + total_time_budget
    try:
        tool_run = run_tool_calling_completion(
            provider=provider,
            request=completion_request,
            registry=active_registry,
            context=tool_context,
            max_execution_seconds=total_time_budget,
            deadline_monotonic=shared_deadline,
        )
        completion = tool_run.response
    except AIProviderContextLimitError:
        tighter_limit = max(0, min(4, context.context_messages_used - 2))
        context = assemble_context_window(
            conversation=conversation,
            history_messages=existing_messages,
            pending_user_content=cleaned_content,
            hospital=conversation.hospital,
            liaison_role=required_role,
            settings=cfg,
            max_recent_override=tighter_limit,
            authorized_hospitals=assigned_hospitals,
        )
        retry_request = AICompletionRequest(
            messages=context.turns,
            model=provider.model_name,
            max_tokens=cfg.AI_MAX_OUTPUT_TOKENS,
            temperature=cfg.AI_TEMPERATURE,
        )
        try:
            tool_run = run_tool_calling_completion(
                provider=provider,
                request=retry_request,
                registry=active_registry,
                context=tool_context,
                max_execution_seconds=total_time_budget,
                deadline_monotonic=shared_deadline,
            )
            completion = tool_run.response
        except AIProviderError as exc:
            _record_ai_failure_audit(
                session,
                user=user,
                conversation=conversation,
                error_category=type(exc).__name__,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            raise
    except AIProviderError as exc:
        _record_ai_failure_audit(
            session,
            user=user,
            conversation=conversation,
            error_category=type(exc).__name__,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        raise

    now = datetime.now(timezone.utc)
    user_payload = {"prompt_injection_flagged": True} if injection_flagged else None
    sources, retrieval_metadata = build_assistant_source_attribution(tool_run.executed_tools)
    assistant_structured_payload: dict[str, object] = {
        "advisory_only": True,
        "is_ai_generated": True,
        "provider": completion.provider_name,
        "finish_reason": completion.finish_reason,
        "context_messages_used": context.context_messages_used,
        "context_summary_applied": context.summary_applied,
        "retrieval_metadata": retrieval_metadata.model_dump(mode="json"),
    }
    if sources:
        assistant_structured_payload["sources"] = [
            src.model_dump(mode="json") for src in sources
        ]
    if tool_run.executed_tools:
        succeeded_tools = [
            record.tool_name for record in tool_run.executed_tools if record.status == "ok"
        ]
        failed_tools = [
            record.tool_name for record in tool_run.executed_tools if record.status != "ok"
        ]
        assistant_structured_payload["tools_executed"] = succeeded_tools
        if failed_tools:
            assistant_structured_payload["failed_tools"] = failed_tools
        assistant_structured_payload["tool_executions"] = [
            {"tool_name": record.tool_name, "status": record.status}
            for record in tool_run.executed_tools
        ]
        assistant_structured_payload["tool_rounds"] = tool_run.rounds_executed

    user_message = ConversationMessage(
        conversation_id=conversation.id,
        sender_user_id=user.id,
        role=MessageRole.USER,
        sequence_number=next_seq,
        content=cleaned_content,
        structured_payload=user_payload,
    )
    assistant_message = ConversationMessage(
        conversation_id=conversation.id,
        sender_user_id=None,
        role=MessageRole.ASSISTANT,
        sequence_number=next_seq + 1,
        content=completion.content,
        model_name=completion.model_name,
        token_usage=completion.usage.model_dump() if completion.usage is not None else None,
        structured_payload=assistant_structured_payload,
    )
    session.add_all([user_message, assistant_message])

    if next_seq == 1 and conversation.title in {DEFAULT_REFERRING_TITLE, DEFAULT_RECEIVING_TITLE}:
        conversation.title = _auto_title_from_prompt(cleaned_content)
    conversation.last_message_at = now

    memory = persist_conversation_memory_state(
        session,
        conversation=conversation,
        context=context,
        model_name=completion.model_name,
    )

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=conversation.hospital_id,
        action="AI_MESSAGE_EXCHANGED",
        resource_type="conversation",
        resource_id=str(conversation.id),
        details={
            "user_sequence": next_seq,
            "assistant_sequence": next_seq + 1,
            "provider": completion.provider_name,
            "model_name": completion.model_name,
            "context_messages_used": context.context_messages_used,
            "context_summary_applied": context.summary_applied,
            "prompt_injection_flagged": injection_flagged,
            "tools_executed_count": len(tool_run.executed_tools),
            "tools_succeeded_count": sum(1 for r in tool_run.executed_tools if r.status == "ok"),
            "tools_failed_count": sum(1 for r in tool_run.executed_tools if r.status != "ok"),
            "sources_count": len(sources),
            "retrieval_status": retrieval_metadata.retrieval_status,
            "tool_rounds": tool_run.rounds_executed,
            "tool_executions": [
                {"tool_name": r.tool_name, "status": r.status}
                for r in tool_run.executed_tools
            ],
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(conversation)
    session.refresh(user_message)
    session.refresh(assistant_message)
    if memory is not None:
        session.refresh(memory)

    visible_total = _count_visible_messages(session, conversation.id)

    return SendMessageResponse(
        conversation=_serialize_conversation_summary(
            conversation,
            message_count=visible_total,
            has_memory_summary=bool(memory and memory.summary_text),
        ),
        user_message=ConversationMessageResponse.model_validate(user_message),
        assistant_message=ConversationMessageResponse.model_validate(assistant_message),
        memory=(
            ConversationMemoryResponse.model_validate(memory) if memory is not None else None
        ),
        context_messages_used=context.context_messages_used,
        context_summary_applied=context.summary_applied,
    )
