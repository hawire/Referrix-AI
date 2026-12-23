"""Authenticated endpoints for managing and inspecting verified hospital resources."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import extract_request_audit_context, get_current_user, require_roles
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.matching import (
    HospitalResourceCreateRequest,
    HospitalResourceResponse,
    HospitalResourceUpdateRequest,
)
from app.services.hospital_resource_service import (
    ResourceAccessDeniedError,
    ResourceConflictError,
    ResourceNotFoundError,
    ResourceValidationError,
    create_hospital_resource,
    list_hospital_resources,
    update_hospital_resource,
)

router = APIRouter(prefix="/hospitals/{hospital_id}/resources", tags=["hospital-resources"])


@router.get(
    "",
    response_model=list[HospitalResourceResponse],
    summary="List hospital resource capacity records with verification provenance",
)
def list_resources_endpoint(
    hospital_id: uuid.UUID,
    include_inactive: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[HospitalResourceResponse]:
    """Return active resource capacities and verification metadata for an active hospital."""
    try:
        return list_hospital_resources(
            db,
            user=current_user,
            hospital_id=hospital_id,
            include_inactive=include_inactive,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ResourceAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post(
    "",
    response_model=HospitalResourceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a hospital resource capacity or equipment record",
)
def create_resource_endpoint(
    hospital_id: uuid.UUID,
    payload: HospitalResourceCreateRequest,
    request: Request,
    current_user: User = Depends(
        require_roles(UserRole.SUPER_ADMIN, UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON)
    ),
    db: Session = Depends(get_db),
) -> HospitalResourceResponse:
    """Create a hospital resource item (Receiving Liaison for assigned hospital or Super Admin)."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return create_hospital_resource(
            db,
            user=current_user,
            hospital_id=hospital_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ResourceAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ResourceConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ResourceValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc


@router.patch(
    "/{resource_id}",
    response_model=HospitalResourceResponse,
    summary="Update or attest verification of a hospital resource capacity record",
)
def update_resource_endpoint(
    hospital_id: uuid.UUID,
    resource_id: uuid.UUID,
    payload: HospitalResourceUpdateRequest,
    request: Request,
    current_user: User = Depends(
        require_roles(UserRole.SUPER_ADMIN, UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON)
    ),
    db: Session = Depends(get_db),
) -> HospitalResourceResponse:
    """Update capacity numbers, availability status, or verification status within scope."""
    client_ip, user_agent = extract_request_audit_context(request)
    try:
        return update_hospital_resource(
            db,
            user=current_user,
            hospital_id=hospital_id,
            resource_id=resource_id,
            payload=payload,
            ip_address=client_ip,
            user_agent=user_agent,
        )
    except ResourceNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ResourceAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ResourceConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ResourceValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
