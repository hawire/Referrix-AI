"""Super Admin hospital management endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import require_super_admin
from app.db.session import get_db
from app.models.enums import DataOrigin
from app.models.user import User
from app.schemas.hospital import (
    HospitalCreateRequest,
    HospitalDetailResponse,
    HospitalStatusUpdateRequest,
    HospitalUpdateRequest,
    build_hospital_detail_response,
)
from app.services.hospital_service import (
    HospitalAlreadyExistsError,
    create_hospital,
    get_hospital_detail,
    list_hospitals,
    set_hospital_active_status,
    update_hospital,
)
from app.services.user_service import HospitalNotFoundError

router = APIRouter(prefix="/admin/hospitals", tags=["super-admin-hospitals"])


@router.get(
    "",
    response_model=list[HospitalDetailResponse],
    summary="List and filter registered hospitals",
)
def admin_list_hospitals(
    q: str | None = Query(default=None, max_length=120),
    city: str | None = Query(default=None, max_length=120),
    region: str | None = Query(default=None, max_length=120),
    is_active: bool | None = Query(default=None),
    data_origin: DataOrigin | None = Query(default=None),
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[HospitalDetailResponse]:
    """List registered hospitals with search and filtering for Super Admin."""
    rows = list_hospitals(
        db,
        q=q,
        city=city,
        region=region,
        is_active=is_active,
        data_origin=data_origin,
    )
    return [
        build_hospital_detail_response(
            hospital,
            department_count=dept_count,
            active_liaison_count=liaison_count,
        )
        for hospital, dept_count, liaison_count in rows
    ]


@router.post(
    "",
    response_model=HospitalDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new hospital",
)
def admin_create_hospital(
    payload: HospitalCreateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDetailResponse:
    """Register a new hospital facility (Super Admin only)."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    try:
        hospital, dept_count, liaison_count = create_hospital(
            db,
            actor=actor,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except HospitalAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return build_hospital_detail_response(
        hospital,
        department_count=dept_count,
        active_liaison_count=liaison_count,
    )


@router.get(
    "/{hospital_id}",
    response_model=HospitalDetailResponse,
    summary="Retrieve registered hospital details",
)
def admin_get_hospital(
    hospital_id: uuid.UUID,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDetailResponse:
    """Return full details for a registered hospital."""
    try:
        hospital, dept_count, liaison_count = get_hospital_detail(db, hospital_id=hospital_id)
    except HospitalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_hospital_detail_response(
        hospital,
        department_count=dept_count,
        active_liaison_count=liaison_count,
    )


@router.patch(
    "/{hospital_id}",
    response_model=HospitalDetailResponse,
    summary="Edit registered hospital details",
)
def admin_update_hospital(
    hospital_id: uuid.UUID,
    payload: HospitalUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDetailResponse:
    """Update hospital profile metadata (Super Admin only)."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    try:
        hospital, dept_count, liaison_count = update_hospital(
            db,
            actor=actor,
            hospital_id=hospital_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except HospitalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except HospitalAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return build_hospital_detail_response(
        hospital,
        department_count=dept_count,
        active_liaison_count=liaison_count,
    )


@router.patch(
    "/{hospital_id}/status",
    response_model=HospitalDetailResponse,
    summary="Activate or deactivate a hospital",
)
def admin_update_hospital_status(
    hospital_id: uuid.UUID,
    payload: HospitalStatusUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDetailResponse:
    """Activate or deactivate a hospital facility (Super Admin only)."""
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    try:
        hospital, dept_count, liaison_count = set_hospital_active_status(
            db,
            actor=actor,
            hospital_id=hospital_id,
            is_active=payload.is_active,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except HospitalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_hospital_detail_response(
        hospital,
        department_count=dept_count,
        active_liaison_count=liaison_count,
    )
