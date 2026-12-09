"""Authenticated endpoints for Phase 8 referral A4 PDF document generation and secure download."""

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_any_liaison, require_referring_liaison
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.document import (
    ReferralDocumentGenerateRequest,
    ReferralDocumentListResponse,
    ReferralDocumentSummaryResponse,
)
from app.services.document_service import (
    DocumentAccessDeniedError,
    DocumentNotFoundError,
    DocumentValidationError,
    generate_draft_document,
    list_draft_documents,
    list_referral_documents,
    load_authorized_document_download,
)

router = APIRouter(prefix="/referrals", tags=["referral-documents"])


@router.post(
    "/drafts/{draft_id}/documents",
    response_model=ReferralDocumentSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate or regenerate an institutional A4 PDF packet from a referral draft",
)
def generate_draft_document_endpoint(
    draft_id: uuid.UUID,
    request: Request,
    payload: ReferralDocumentGenerateRequest | None = Body(default=None),
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDocumentSummaryResponse:
    """Generate a new versioned PDF document stored in private backend storage."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return generate_draft_document(
            db,
            user=current_user,
            draft_id=draft_id,
            title=payload.title if payload else None,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.get(
    "/drafts/{draft_id}/documents",
    response_model=ReferralDocumentListResponse,
    summary="List versioned PDF documents generated for an owned referral draft",
)
def list_draft_documents_endpoint(
    draft_id: uuid.UUID,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferralDocumentListResponse:
    """Return document versions and outdated status relative to the latest draft version."""
    try:
        return list_draft_documents(db, user=current_user, draft_id=draft_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/{referral_id}/documents",
    response_model=ReferralDocumentListResponse,
    summary="List PDF documents attached to an authorized referral",
)
def list_referral_documents_endpoint(
    referral_id: uuid.UUID,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> ReferralDocumentListResponse:
    """Return referral document versions visible to authorized referring or receiving liaisons."""
    try:
        return list_referral_documents(db, user=current_user, referral_id=referral_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/documents/{document_id}/download",
    summary="Securely preview or download a generated referral PDF packet",
)
def download_referral_document_endpoint(
    document_id: uuid.UUID,
    request: Request,
    inline: bool = Query(default=False),
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> Response:
    """Stream validated private PDF bytes after verifying role, hospital scope, and checksum."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        pdf_bytes, filename, _ = load_authorized_document_download(
            db,
            user=current_user,
            document_id=document_id,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except DocumentAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    disposition = "inline" if inline else "attachment"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )
