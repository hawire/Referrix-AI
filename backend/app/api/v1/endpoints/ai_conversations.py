"""Authenticated hospital-scoped AI conversation and persistent memory endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_any_liaison
from app.api.v1.endpoints._ai_errors import raise_ai_provider_http_error
from app.core.config import get_settings
from app.db.session import get_db
from app.models.enums import ConversationStatus
from app.models.user import User
from app.schemas.ai import (
    AIProviderStatusResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationSummaryResponse,
    ConversationUpdateRequest,
    SendMessageRequest,
    SendMessageResponse,
)
from app.services.ai.base import AIProviderClient, AIProviderError
from app.services.ai.factory import get_ai_provider_status
from app.services.ai_conversation_service import (
    ConversationAccessDeniedError,
    ConversationArchivedError,
    ConversationNotFoundError,
    ConversationValidationError,
    archive_conversation,
    create_conversation,
    get_conversation_detail,
    list_conversations,
    send_message,
    update_conversation,
)

router = APIRouter(prefix="/ai", tags=["ai-conversations"])


def get_optional_ai_provider() -> AIProviderClient | None:
    """FastAPI dependency hook allowing clean provider injection in tests."""
    return None


@router.get(
    "/status",
    response_model=AIProviderStatusResponse,
    summary="Check backend AI provider readiness without exposing secrets",
)
def read_ai_provider_status(
    _: User = Depends(require_any_liaison),
) -> AIProviderStatusResponse:
    """Return non-sensitive AI configuration status for authorized liaisons."""
    return AIProviderStatusResponse.model_validate(
        get_ai_provider_status(get_settings()).model_dump()
    )


@router.post(
    "/conversations",
    response_model=ConversationSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start a new hospital-scoped AI conversation",
)
def create_ai_conversation(
    payload: ConversationCreateRequest,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    """Create a persistent AI conversation owned by the calling liaison."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return create_conversation(
            db,
            user=current_user,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConversationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    summary="List caller's AI conversations with pagination",
)
def list_ai_conversations(
    hospital_id: uuid.UUID | None = Query(default=None),
    status_filter: ConversationStatus | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ConversationListResponse:
    """Return paginated conversations belonging strictly to the authenticated liaison."""
    try:
        return list_conversations(
            db,
            user=current_user,
            hospital_id=hospital_id,
            status_filter=status_filter,
            include_archived=include_archived,
            limit=limit,
            offset=offset,
            settings=get_settings(),
        )
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Retrieve conversation detail, paginated messages, and memory state",
)
def read_ai_conversation_detail(
    conversation_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Return conversation history only when owned by caller on an active assignment."""
    try:
        return get_conversation_detail(
            db,
            user=current_user,
            conversation_id=conversation_id,
            limit=limit,
            offset=offset,
            settings=get_settings(),
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=SendMessageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send a message and receive a bounded-memory AI advisory response",
)
def send_ai_conversation_message(
    conversation_id: uuid.UUID,
    payload: SendMessageRequest,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
    ai_provider: AIProviderClient | None = Depends(get_optional_ai_provider),
) -> SendMessageResponse:
    """Persist user message, apply memory window, invoke AI provider, and store assistant reply."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return send_message(
            db,
            user=current_user,
            conversation_id=conversation_id,
            raw_content=payload.content,
            settings=get_settings(),
            ai_provider=ai_provider,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConversationArchivedError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ConversationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except AIProviderError as exc:
        raise_ai_provider_http_error(exc)


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationSummaryResponse,
    summary="Rename an owned AI conversation",
)
def rename_ai_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdateRequest,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    """Update conversation title strictly for the owning authorized liaison."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_conversation(
            db,
            user=current_user,
            conversation_id=conversation_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ConversationValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/conversations/{conversation_id}/archive",
    response_model=ConversationSummaryResponse,
    summary="Archive an owned AI conversation",
)
def archive_ai_conversation(
    conversation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    """Archive an existing conversation thread while preserving its full history."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return archive_conversation(
            db,
            user=current_user,
            conversation_id=conversation_id,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ConversationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConversationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
