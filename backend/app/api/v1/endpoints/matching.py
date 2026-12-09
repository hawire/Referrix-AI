"""Authenticated endpoints for deterministic Phase 9 hospital matching and destination selection."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_referring_liaison
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import HospitalSummary
from app.schemas.matching import (
    DraftSelectDestinationRequest,
    HospitalMatchRequest,
    HospitalMatchResponse,
)
from app.services.matching_service import (
    MatchingAccessDeniedError,
    MatchingNotFoundError,
    MatchingValidationError,
    match_hospitals_for_referral,
    select_draft_destination,
)

router = APIRouter(tags=["hospital-matching"])


@router.post(
    "/matching/hospitals",
    response_model=HospitalMatchResponse,
    summary="Recommend receiving hospitals using verified specialties, departments, resources, and location",
)
def match_hospitals_endpoint(
    payload: HospitalMatchRequest,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> HospitalMatchResponse:
    """Run explainable deterministic hospital resource matching without AI-invented capacity."""
    try:
        return match_hospitals_for_referral(db, user=current_user, payload=payload)
    except MatchingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MatchingAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MatchingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/referrals/drafts/{draft_id}/select-destination",
    response_model=HospitalSummary,
    summary="Record authorized Referring Liaison selection of a destination hospital on a draft",
)
def select_draft_destination_endpoint(
    draft_id: uuid.UUID,
    payload: DraftSelectDestinationRequest,
    request: Request,
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> HospitalSummary:
    """Confirm destination hospital selection under human control before PDF generation/submission."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return select_draft_destination(
            db,
            user=current_user,
            draft_id=draft_id,
            destination_hospital_id=payload.destination_hospital_id,
            selection_notes=payload.selection_notes,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except MatchingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except MatchingAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MatchingValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
