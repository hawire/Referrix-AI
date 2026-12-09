"""Super Admin canonical medical specialty catalog endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_super_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.specialty import (
    SpecialtyCreateRequest,
    SpecialtyDetailResponse,
    SpecialtyStatusUpdateRequest,
    SpecialtyUpdateRequest,
    build_specialty_detail_response,
)
from app.services.specialty_service import (
    SpecialtyAlreadyExistsError,
    SpecialtyNotFoundError,
    create_specialty,
    get_specialty_detail,
    list_specialties,
    set_specialty_active_status,
    update_specialty,
)

router = APIRouter(prefix="/admin/specialties", tags=["super-admin-specialties"])


@router.get(
    "",
    response_model=list[SpecialtyDetailResponse],
    summary="List and filter canonical specialties",
)
def admin_list_specialties(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=100),
    is_active: bool | None = Query(default=None),
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[SpecialtyDetailResponse]:
    """List canonical specialties with optional search, category, and active-status filters."""
    rows = list_specialties(db, q=q, category=category, is_active=is_active)
    return [
        build_specialty_detail_response(specialty, department_count=dept_count)
        for specialty, dept_count in rows
    ]


@router.post(
    "",
    response_model=SpecialtyDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a canonical specialty",
)
def admin_create_specialty(
    payload: SpecialtyCreateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> SpecialtyDetailResponse:
    """Create a canonical medical specialty in the global catalog (Super Admin only)."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        specialty, dept_count = create_specialty(
            db,
            actor=actor,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except SpecialtyAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return build_specialty_detail_response(specialty, department_count=dept_count)


@router.get(
    "/{specialty_id}",
    response_model=SpecialtyDetailResponse,
    summary="Retrieve canonical specialty details",
)
def admin_get_specialty(
    specialty_id: uuid.UUID,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> SpecialtyDetailResponse:
    """Return full details for a canonical specialty."""
    try:
        specialty, dept_count = get_specialty_detail(db, specialty_id=specialty_id)
    except SpecialtyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_specialty_detail_response(specialty, department_count=dept_count)


@router.patch(
    "/{specialty_id}",
    response_model=SpecialtyDetailResponse,
    summary="Update canonical specialty details",
)
def admin_update_specialty(
    specialty_id: uuid.UUID,
    payload: SpecialtyUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> SpecialtyDetailResponse:
    """Update canonical specialty metadata (Super Admin only)."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        specialty, dept_count = update_specialty(
            db,
            actor=actor,
            specialty_id=specialty_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except SpecialtyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SpecialtyAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return build_specialty_detail_response(specialty, department_count=dept_count)


@router.patch(
    "/{specialty_id}/status",
    response_model=SpecialtyDetailResponse,
    summary="Activate or deactivate a canonical specialty",
)
def admin_update_specialty_status(
    specialty_id: uuid.UUID,
    payload: SpecialtyStatusUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> SpecialtyDetailResponse:
    """Activate or deactivate a canonical specialty while preserving links."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        specialty, dept_count = set_specialty_active_status(
            db,
            actor=actor,
            specialty_id=specialty_id,
            is_active=payload.is_active,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except SpecialtyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_specialty_detail_response(specialty, department_count=dept_count)
