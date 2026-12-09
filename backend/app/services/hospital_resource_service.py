"""Service for hospital resource inventory management and verification provenance."""

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.enums import LiaisonRole, ResourceAvailabilityStatus, UserRole, VerificationStatus
from app.models.hospital import Hospital, HospitalDepartment, HospitalResource, Specialty
from app.models.user import User
from app.schemas.matching import (
    HospitalResourceCreateRequest,
    HospitalResourceResponse,
    HospitalResourceUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.services.hospital_scope_service import list_active_role_assignments

RESOURCE_STALE_HOURS = 72


class ResourceNotFoundError(Exception):
    """Raised when hospital, department, specialty, or resource does not exist."""


class ResourceAccessDeniedError(Exception):
    """Raised when caller lacks permission to view or verify resources at a hospital."""


class ResourceValidationError(Exception):
    """Raised when capacity bounds or foreign keys violate domain rules."""


class ResourceConflictError(Exception):
    """Raised when a duplicate resource tuple already exists at a hospital."""


def serialize_hospital_resource(res: HospitalResource, *, now: datetime | None = None) -> HospitalResourceResponse:
    """Serialize a HospitalResource ORM record with verification & freshness flags."""
    ref_now = now or datetime.now(timezone.utc)
    is_verified = res.verification_status == VerificationStatus.VERIFIED and not res.is_demo_data
    verified_ref = res.verified_at
    if verified_ref is not None and verified_ref.tzinfo is None:
        verified_ref = verified_ref.replace(tzinfo=timezone.utc)
    is_stale = bool(
        is_verified
        and verified_ref is not None
        and (ref_now - verified_ref) > timedelta(hours=RESOURCE_STALE_HOURS)
    )
    if res.verification_status == VerificationStatus.STALE:
        is_stale = True
        is_verified = False

    return HospitalResourceResponse(
        id=res.id,
        hospital_id=res.hospital_id,
        department_id=res.department_id,
        department_name=res.department.name if res.department else None,
        specialty_id=res.specialty_id,
        specialty_name=res.specialty.name if res.specialty else None,
        resource_type=res.resource_type,
        name=res.name,
        code=res.code,
        total_capacity=res.total_capacity,
        available_capacity=res.available_capacity,
        unit=res.unit,
        availability_status=res.availability_status,
        verification_status=res.verification_status,
        is_verified=is_verified,
        is_stale=is_stale,
        is_demo_data=res.is_demo_data,
        verified_by_user_id=res.verified_by_user_id,
        verified_by_name=res.verified_by_user.full_name if res.verified_by_user else None,
        verified_at=res.verified_at,
        verification_notes=res.verification_notes,
        is_active=res.is_active,
        created_at=res.created_at,
        updated_at=res.updated_at,
    )


def _assert_can_mutate_hospital_resources(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID,
) -> Hospital:
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise ResourceNotFoundError("Hospital not found.")
    if user.role == UserRole.SUPER_ADMIN:
        return hospital
    if user.role == UserRole.RECEIVING_LIAISON:
        allowed = {
            a.hospital_id
            for a in list_active_role_assignments(session, user=user, required_role=LiaisonRole.RECEIVING)
        }
        if hospital_id in allowed:
            return hospital
    raise ResourceAccessDeniedError(
        "Only a Super Admin or an active Receiving Liaison for this hospital may update resources."
    )


def _validate_department_and_specialty_links(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID | None,
    specialty_id: uuid.UUID | None,
) -> uuid.UUID | None:
    resolved_specialty_id = specialty_id
    if department_id is not None:
        dept = session.get(HospitalDepartment, department_id)
        if dept is None or dept.hospital_id != hospital_id:
            raise ResourceValidationError("Selected department does not belong to this hospital.")
        if resolved_specialty_id is None:
            resolved_specialty_id = dept.specialty_id
    if resolved_specialty_id is not None:
        spec = session.get(Specialty, resolved_specialty_id)
        if spec is None:
            raise ResourceValidationError("Selected specialty does not exist.")
    return resolved_specialty_id


def list_hospital_resources(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID,
    include_inactive: bool = False,
) -> list[HospitalResourceResponse]:
    """List resources for an authorized hospital view."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise ResourceNotFoundError("Hospital not found.")
    if not hospital.is_active and user.role != UserRole.SUPER_ADMIN:
        raise ResourceAccessDeniedError("Hospital is inactive.")

    stmt = (
        select(HospitalResource)
        .options(
            selectinload(HospitalResource.department),
            selectinload(HospitalResource.specialty),
            selectinload(HospitalResource.verified_by_user),
        )
        .where(HospitalResource.hospital_id == hospital_id)
        .order_by(HospitalResource.resource_type.asc(), HospitalResource.name.asc())
    )
    if not include_inactive:
        stmt = stmt.where(HospitalResource.is_active.is_(True))
    rows = list(session.scalars(stmt).all())
    return [serialize_hospital_resource(row) for row in rows]


def create_hospital_resource(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID,
    payload: HospitalResourceCreateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalResourceResponse:
    """Register a hospital resource with explicit verification provenance."""
    _assert_can_mutate_hospital_resources(session, user=user, hospital_id=hospital_id)
    resolved_specialty = _validate_department_and_specialty_links(
        session,
        hospital_id=hospital_id,
        department_id=payload.department_id,
        specialty_id=payload.specialty_id,
    )

    now = datetime.now(timezone.utc)
    if payload.verify_now:
        verif_status = VerificationStatus.VERIFIED
        verified_by = user.id
        verified_at = now
        avail_status = payload.availability_status
    else:
        verif_status = VerificationStatus.UNVERIFIED
        verified_by = None
        verified_at = None
        avail_status = (
            payload.availability_status
            if payload.availability_status in {ResourceAvailabilityStatus.UNKNOWN, ResourceAvailabilityStatus.UNAVAILABLE, ResourceAvailabilityStatus.MAINTENANCE}
            else ResourceAvailabilityStatus.UNKNOWN
        )

    resource = HospitalResource(
        hospital_id=hospital_id,
        department_id=payload.department_id,
        specialty_id=resolved_specialty,
        resource_type=payload.resource_type,
        name=payload.name.strip(),
        code=payload.code.strip() if payload.code else None,
        total_capacity=payload.total_capacity,
        available_capacity=payload.available_capacity,
        unit=payload.unit.strip() if payload.unit else None,
        availability_status=avail_status,
        verification_status=verif_status,
        is_demo_data=False,
        verified_by_user_id=verified_by,
        verified_at=verified_at,
        verification_notes=payload.verification_notes.strip() if payload.verification_notes else None,
        is_active=True,
    )
    session.add(resource)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ResourceConflictError(
            "A resource with the same type and name already exists for this hospital."
        ) from exc

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=hospital_id,
        action="HOSPITAL_RESOURCE_CREATED",
        resource_type="hospital_resource",
        resource_id=str(resource.id),
        details={
            "resource_type": resource.resource_type.value,
            "availability_status": resource.availability_status.value,
            "verification_status": resource.verification_status.value,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded = session.scalar(
        select(HospitalResource)
        .options(
            selectinload(HospitalResource.department),
            selectinload(HospitalResource.specialty),
            selectinload(HospitalResource.verified_by_user),
        )
        .where(HospitalResource.id == resource.id)
    )
    assert loaded is not None
    return serialize_hospital_resource(loaded)


def update_hospital_resource(
    session: Session,
    *,
    user: User,
    hospital_id: uuid.UUID,
    resource_id: uuid.UUID,
    payload: HospitalResourceUpdateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalResourceResponse:
    """Update hospital resource capacities and verification attestation cleanly."""
    _assert_can_mutate_hospital_resources(session, user=user, hospital_id=hospital_id)
    resource = session.scalar(
        select(HospitalResource)
        .options(
            selectinload(HospitalResource.department),
            selectinload(HospitalResource.specialty),
            selectinload(HospitalResource.verified_by_user),
        )
        .where(HospitalResource.id == resource_id, HospitalResource.hospital_id == hospital_id)
    )
    if resource is None:
        raise ResourceNotFoundError("Hospital resource not found.")

    fields_set = payload.model_fields_set
    next_dept = payload.department_id if "department_id" in fields_set else resource.department_id
    next_spec = payload.specialty_id if "specialty_id" in fields_set else resource.specialty_id
    resolved_spec = _validate_department_and_specialty_links(
        session,
        hospital_id=hospital_id,
        department_id=next_dept,
        specialty_id=next_spec,
    )
    if "department_id" in fields_set:
        resource.department_id = next_dept
    if "specialty_id" in fields_set or "department_id" in fields_set:
        resource.specialty_id = resolved_spec
    if "name" in fields_set and payload.name is not None:
        resource.name = payload.name.strip()
    if "code" in fields_set:
        resource.code = payload.code.strip() if payload.code else None
    if "total_capacity" in fields_set:
        resource.total_capacity = payload.total_capacity
    if "available_capacity" in fields_set:
        resource.available_capacity = payload.available_capacity
    if (
        resource.total_capacity is not None
        and resource.available_capacity is not None
        and resource.available_capacity > resource.total_capacity
    ):
        raise ResourceValidationError("available_capacity cannot exceed total_capacity.")
    if "unit" in fields_set:
        resource.unit = payload.unit.strip() if payload.unit else None
    if "availability_status" in fields_set and payload.availability_status is not None:
        resource.availability_status = payload.availability_status
    if "verification_notes" in fields_set:
        resource.verification_notes = payload.verification_notes.strip() if payload.verification_notes else None
    if "is_active" in fields_set and payload.is_active is not None:
        resource.is_active = payload.is_active

    if payload.verify_now is True:
        resource.verification_status = VerificationStatus.VERIFIED
        resource.is_demo_data = False
        resource.verified_by_user_id = user.id
        resource.verified_at = datetime.now(timezone.utc)
    elif payload.verify_now is False:
        resource.verification_status = VerificationStatus.UNVERIFIED

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise ResourceConflictError(
            "Updating resource failed due to a duplicate name/type conflict."
        ) from exc

    record_audit_log(
        session,
        actor_user_id=user.id,
        hospital_id=hospital_id,
        action="HOSPITAL_RESOURCE_UPDATED",
        resource_type="hospital_resource",
        resource_id=str(resource.id),
        details={
            "availability_status": resource.availability_status.value,
            "verification_status": resource.verification_status.value,
            "available_capacity": resource.available_capacity,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(resource)
    return serialize_hospital_resource(resource)
