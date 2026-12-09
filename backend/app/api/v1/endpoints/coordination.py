"""Authenticated endpoints for Phase 12 appointments and patient transfer coordination."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    extract_request_audit_context,
    require_any_liaison,
    require_receiving_liaison,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.coordination import (
    AppointmentCreateRequest,
    AppointmentResponse,
    AppointmentUpdateRequest,
    TransferCreateRequest,
    TransferResponse,
    TransferUpdateRequest,
)
from app.services.coordination_service import (
    create_referral_appointment,
    create_referral_transfer,
    update_referral_appointment,
    update_referral_transfer,
)
from app.services.referral_workflow_service import (
    ReferralAccessDeniedError,
    ReferralConflictError,
    ReferralNotFoundError,
    ReferralValidationError,
)

router = APIRouter(prefix="/referrals/{referral_id}", tags=["appointments-transfers"])


@router.post(
    "/appointments",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Schedule or confirm a receiving hospital appointment for an accepted referral",
)
def create_appointment_endpoint(
    referral_id: uuid.UUID,
    payload: AppointmentCreateRequest,
    request: Request,
    current_user: User = Depends(require_receiving_liaison),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    """Create a scheduled or confirmed intake appointment."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return create_referral_appointment(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.patch(
    "/appointments/{appointment_id}",
    response_model=AppointmentResponse,
    summary="Update or confirm a receiving hospital appointment",
)
def update_appointment_endpoint(
    referral_id: uuid.UUID,
    appointment_id: uuid.UUID,
    payload: AppointmentUpdateRequest,
    request: Request,
    current_user: User = Depends(require_receiving_liaison),
    db: Session = Depends(get_db),
) -> AppointmentResponse:
    """Modify scheduled times, clinician details, or appointment status."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_referral_appointment(
            db,
            user=current_user,
            referral_id=referral_id,
            appointment_id=appointment_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.post(
    "/transfers",
    response_model=TransferResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Initiate inter-hospital patient transfer coordination",
)
def create_transfer_endpoint(
    referral_id: uuid.UUID,
    payload: TransferCreateRequest,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> TransferResponse:
    """Create a transfer coordination plan for an accepted referral."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return create_referral_transfer(
            db,
            user=current_user,
            referral_id=referral_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ReferralValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.patch(
    "/transfers/{transfer_id}",
    response_model=TransferResponse,
    summary="Advance transfer progress and complete patient handover",
)
def update_transfer_endpoint(
    referral_id: uuid.UUID,
    transfer_id: uuid.UUID,
    payload: TransferUpdateRequest,
    request: Request,
    current_user: User = Depends(require_any_liaison),
    db: Session = Depends(get_db),
) -> TransferResponse:
    """Update transfer dispatch, transit, arrival, or handover completion state."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_referral_transfer(
            db,
            user=current_user,
            referral_id=referral_id,
            transfer_id=transfer_id,
            payload=payload,
            settings=get_settings(),
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ReferralNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ReferralAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ReferralConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
