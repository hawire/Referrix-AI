"""Super Admin hospital department management endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, require_super_admin
from app.db.session import get_db
from app.models.user import User
from app.schemas.department import (
    HospitalDepartmentCreateRequest,
    HospitalDepartmentDetailResponse,
    HospitalDepartmentStatusUpdateRequest,
    HospitalDepartmentUpdateRequest,
    build_department_detail_response,
)
from app.services.department_service import (
    DepartmentAlreadyExistsError,
    create_hospital_department,
    get_hospital_department_detail,
    list_hospital_departments,
    set_hospital_department_active_status,
    update_hospital_department,
)
from app.services.specialty_service import (
    InactiveSpecialtyError,
    SpecialtyNotFoundError,
)
from app.services.user_service import DepartmentNotFoundError, HospitalNotFoundError

router = APIRouter(
    prefix="/admin/hospitals/{hospital_id}/departments",
    tags=["super-admin-departments"],
)


@router.get(
    "",
    response_model=list[HospitalDepartmentDetailResponse],
    summary="List and filter departments belonging to a hospital",
)
def admin_list_hospital_departments(
    hospital_id: uuid.UUID,
    q: str | None = Query(default=None, max_length=120),
    specialty_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[HospitalDepartmentDetailResponse]:
    """List operational departments within a registered hospital with search and filters."""
    try:
        rows = list_hospital_departments(
            db,
            hospital_id=hospital_id,
            q=q,
            specialty_id=specialty_id,
            is_active=is_active,
        )
    except HospitalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return [
        build_department_detail_response(
            department,
            active_liaison_count=liaison_count,
            resource_count=resource_count,
        )
        for department, liaison_count, resource_count in rows
    ]


@router.post(
    "",
    response_model=HospitalDepartmentDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a department for a hospital",
)
def admin_create_hospital_department(
    hospital_id: uuid.UUID,
    payload: HospitalDepartmentCreateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDepartmentDetailResponse:
    """Create a hospital department and optionally link a canonical specialty."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        department, liaison_count, resource_count = create_hospital_department(
            db,
            actor=actor,
            hospital_id=hospital_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except (HospitalNotFoundError, SpecialtyNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (DepartmentAlreadyExistsError, InactiveSpecialtyError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return build_department_detail_response(
        department,
        active_liaison_count=liaison_count,
        resource_count=resource_count,
    )


@router.get(
    "/{department_id}",
    response_model=HospitalDepartmentDetailResponse,
    summary="Retrieve hospital department details",
)
def admin_get_hospital_department(
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDepartmentDetailResponse:
    """Return full details for a department scoped strictly to its owning hospital."""
    try:
        department, liaison_count, resource_count = get_hospital_department_detail(
            db,
            hospital_id=hospital_id,
            department_id=department_id,
        )
    except (HospitalNotFoundError, DepartmentNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_department_detail_response(
        department,
        active_liaison_count=liaison_count,
        resource_count=resource_count,
    )


@router.patch(
    "/{department_id}",
    response_model=HospitalDepartmentDetailResponse,
    summary="Update hospital department information or specialty link",
)
def admin_update_hospital_department(
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    payload: HospitalDepartmentUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDepartmentDetailResponse:
    """Update department attributes or specialty association (Super Admin only)."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        department, liaison_count, resource_count = update_hospital_department(
            db,
            actor=actor,
            hospital_id=hospital_id,
            department_id=department_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except (HospitalNotFoundError, DepartmentNotFoundError, SpecialtyNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (DepartmentAlreadyExistsError, InactiveSpecialtyError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return build_department_detail_response(
        department,
        active_liaison_count=liaison_count,
        resource_count=resource_count,
    )


@router.patch(
    "/{department_id}/status",
    response_model=HospitalDepartmentDetailResponse,
    summary="Activate or deactivate a hospital department",
)
def admin_update_hospital_department_status(
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    payload: HospitalDepartmentStatusUpdateRequest,
    request: Request,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> HospitalDepartmentDetailResponse:
    """Activate or deactivate a department while preserving historical records."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        department, liaison_count, resource_count = set_hospital_department_active_status(
            db,
            actor=actor,
            hospital_id=hospital_id,
            department_id=department_id,
            is_active=payload.is_active,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except (HospitalNotFoundError, DepartmentNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return build_department_detail_response(
        department,
        active_liaison_count=liaison_count,
        resource_count=resource_count,
    )
