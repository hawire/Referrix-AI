"""Authenticated Referring Liaison API endpoints for referral extraction and drafts."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_referring_liaison
from app.api.v1.endpoints.ai_conversations import get_optional_ai_provider
from app.core.config import get_settings
from app.db.session import get_db
from app.models.enums import DraftExtractionStatus, UrgencyLevel
from app.models.user import User
from app.schemas.extraction import (
    ReferralDraftDetailResponse,
    ReferralDraftListResponse,
    ReferralDraftPatchRequest,
)
from app.api.v1.endpoints._ai_errors import raise_ai_provider_http_error
from app.services.ai.base import AIProviderClient, AIProviderError
from app.services.extraction_service import (
    ExtractionAccessDeniedError,
    ExtractionNotFoundError,
    ExtractionValidationError,
    extract_conversation_referral,
    get_referral_draft_detail,
    list_referral_drafts,
    reextract_referral_draft,
    update_referral_draft,
)

router = APIRouter(prefix="/ai", tags=["ai-extraction"])


@router.post(
    "/conversations/{conversation_id}/extract",
    response_model=ReferralDraftDetailResponse,
    summary="Extract structured referral information from an authorized conversation",
)
def extract_referral_from_conversation_endpoint(
    conversation_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
    ai_provider: AIProviderClient | None = Depends(get_optional_ai_provider),
) -> ReferralDraftDetailResponse:
    """Run constrained AI extraction over an owned Referring Liaison conversation into a draft."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return extract_conversation_referral(
            db,
            user=current_user,
            conversation_id=conversation_id,
            settings=get_settings(),
            ai_provider=ai_provider,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ExtractionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtractionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ExtractionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except AIProviderError as exc:
        raise_ai_provider_http_error(exc)


@router.get(
    "/referral-drafts",
    response_model=ReferralDraftListResponse,
    summary="List authorized referral drafts for the current Referring Liaison",
)
def list_referral_drafts_endpoint(
    hospital_id: uuid.UUID | None = Query(default=None),
    conversation_id: uuid.UUID | None = Query(default=None),
    extraction_status: DraftExtractionStatus | None = Query(default=None),
    urgency_level: UrgencyLevel | None = Query(default=None),
    has_conflicts: bool | None = Query(default=None),
    is_validated: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDraftListResponse:
    """Return paginated referral drafts strictly scoped to the calling Referring Liaison."""
    try:
        return list_referral_drafts(
            db,
            user=current_user,
            hospital_id=hospital_id,
            conversation_id=conversation_id,
            extraction_status=extraction_status,
            urgency_level=urgency_level,
            has_conflicts=has_conflicts,
            is_validated=is_validated,
            limit=limit,
            offset=offset,
        )
    except ExtractionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/referral-drafts/{draft_id}",
    response_model=ReferralDraftDetailResponse,
    summary="Retrieve an individual referral draft and extraction metadata",
)
def read_referral_draft_detail_endpoint(
    draft_id: uuid.UUID,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDraftDetailResponse:
    """Retrieve structured referral draft fields and review state."""
    try:
        return get_referral_draft_detail(db, user=current_user, draft_id=draft_id)
    except ExtractionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtractionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.patch(
    "/referral-drafts/{draft_id}",
    response_model=ReferralDraftDetailResponse,
    summary="Apply human corrections or verification statuses to a referral draft",
)
def patch_referral_draft_endpoint(
    draft_id: uuid.UUID,
    payload: ReferralDraftPatchRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDraftDetailResponse:
    """Update extracted draft values while preserving original AI-extracted snapshots."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_referral_draft(
            db,
            user=current_user,
            draft_id=draft_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ExtractionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtractionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ExtractionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/referral-drafts/{draft_id}/reextract",
    response_model=ReferralDraftDetailResponse,
    summary="Re-extract referral details from updated conversation context preserving human edits",
)
def reextract_referral_draft_endpoint(
    draft_id: uuid.UUID,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
    ai_provider: AIProviderClient | None = Depends(get_optional_ai_provider),
) -> ReferralDraftDetailResponse:
    """Re-extract updated conversation messages without overwriting human-verified/corrected values."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return reextract_referral_draft(
            db,
            user=current_user,
            draft_id=draft_id,
            settings=get_settings(),
            ai_provider=ai_provider,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ExtractionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ExtractionAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ExtractionValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except AIProviderError as exc:
        raise_ai_provider_http_error(exc)
