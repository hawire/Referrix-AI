"""Super Admin hospital department management and specialty association service."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.hospital import Hospital, HospitalDepartment, HospitalResource, Specialty
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.department import (
    HospitalDepartmentCreateRequest,
    HospitalDepartmentUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.services.specialty_service import (
    InactiveSpecialtyError,
    SpecialtyNotFoundError,
)
from app.services.user_service import DepartmentNotFoundError, HospitalNotFoundError


class DepartmentAlreadyExistsError(Exception):
    """Raised when a department name or code collides within the same hospital."""


def _require_hospital(session: Session, hospital_id: uuid.UUID) -> Hospital:
    """Fetch a registered hospital or raise HospitalNotFoundError."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Hospital not found.")
    return hospital


def _require_department_in_hospital(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
) -> HospitalDepartment:
    """Verify both hospital existence and department ownership within that hospital."""
    _require_hospital(session, hospital_id)
    department = session.scalar(
        select(HospitalDepartment)
        .options(selectinload(HospitalDepartment.specialty))
        .where(HospitalDepartment.id == department_id)
    )
    if department is None or department.hospital_id != hospital_id:
        raise DepartmentNotFoundError("Department not found in the specified hospital.")
    return department


def _validate_specialty_reference(
    session: Session,
    *,
    specialty_id: uuid.UUID,
    current_specialty_id: uuid.UUID | None = None,
) -> Specialty:
    """Validate that the referenced specialty exists and is active for new associations."""
    specialty = session.get(Specialty, specialty_id)
    if specialty is None:
        raise SpecialtyNotFoundError("Referenced specialty was not found.")
    if specialty_id != current_specialty_id and not specialty.is_active:
        raise InactiveSpecialtyError(
            "Cannot associate a department with an inactive specialty."
        )
    return specialty


def _assert_unique_department_identity(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    name: str | None,
    code: str | None,
    exclude_department_id: uuid.UUID | None = None,
) -> None:
    """Enforce case-insensitive uniqueness of department name (and optional code) per hospital."""
    if name is not None:
        name_stmt = select(HospitalDepartment).where(
            HospitalDepartment.hospital_id == hospital_id,
            func.lower(HospitalDepartment.name) == name.lower(),
        )
        if exclude_department_id is not None:
            name_stmt = name_stmt.where(HospitalDepartment.id != exclude_department_id)
        if session.scalar(name_stmt) is not None:
            raise DepartmentAlreadyExistsError(
                f"A department named '{name}' already exists in this hospital."
            )

    if code is not None:
        code_stmt = select(HospitalDepartment).where(
            HospitalDepartment.hospital_id == hospital_id,
            HospitalDepartment.code.is_not(None),
            func.lower(HospitalDepartment.code) == code.lower(),
        )
        if exclude_department_id is not None:
            code_stmt = code_stmt.where(HospitalDepartment.id != exclude_department_id)
        if session.scalar(code_stmt) is not None:
            raise DepartmentAlreadyExistsError(
                f"A department with code '{code}' already exists in this hospital."
            )


def _fetch_department_counts(
    session: Session,
    department_ids: list[uuid.UUID],
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """Return active liaison assignment counts and resource counts keyed by department_id."""
    if not department_ids:
        return {}, {}

    liaison_rows = session.execute(
        select(
            HospitalLiaisonAssignment.department_id,
            func.count(func.distinct(HospitalLiaisonAssignment.user_id)),
        )
        .join(User, User.id == HospitalLiaisonAssignment.user_id)
        .where(
            HospitalLiaisonAssignment.department_id.in_(department_ids),
            HospitalLiaisonAssignment.is_active.is_(True),
            User.is_active.is_(True),
        )
        .group_by(HospitalLiaisonAssignment.department_id)
    ).all()
    liaison_counts = {did: int(cnt) for did, cnt in liaison_rows if did is not None}

    resource_rows = session.execute(
        select(HospitalResource.department_id, func.count(HospitalResource.id))
        .where(HospitalResource.department_id.in_(department_ids))
        .group_by(HospitalResource.department_id)
    ).all()
    resource_counts = {did: int(cnt) for did, cnt in resource_rows if did is not None}

    return liaison_counts, resource_counts


def list_hospital_departments(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    q: str | None = None,
    specialty_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> list[tuple[HospitalDepartment, int, int]]:
    """List departments within a registered hospital with optional search and filters."""
    _require_hospital(session, hospital_id)

    stmt = (
        select(HospitalDepartment)
        .options(selectinload(HospitalDepartment.specialty))
        .outerjoin(Specialty, HospitalDepartment.specialty_id == Specialty.id)
        .where(HospitalDepartment.hospital_id == hospital_id)
        .order_by(HospitalDepartment.name.asc())
    )

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                HospitalDepartment.name.ilike(pattern),
                HospitalDepartment.code.ilike(pattern),
                HospitalDepartment.description.ilike(pattern),
                Specialty.name.ilike(pattern),
                Specialty.code.ilike(pattern),
            )
        )
    if specialty_id is not None:
        stmt = stmt.where(HospitalDepartment.specialty_id == specialty_id)
    if is_active is not None:
        stmt = stmt.where(HospitalDepartment.is_active.is_(is_active))

    departments = list(session.scalars(stmt).all())
    liaison_counts, resource_counts = _fetch_department_counts(
        session, [d.id for d in departments]
    )
    return [
        (d, liaison_counts.get(d.id, 0), resource_counts.get(d.id, 0))
        for d in departments
    ]


def get_hospital_department_detail(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
) -> tuple[HospitalDepartment, int, int]:
    """Fetch single department detail within the specified hospital."""
    department = _require_department_in_hospital(
        session,
        hospital_id=hospital_id,
        department_id=department_id,
    )
    liaison_counts, resource_counts = _fetch_department_counts(session, [department.id])
    return (
        department,
        liaison_counts.get(department.id, 0),
        resource_counts.get(department.id, 0),
    )


def create_hospital_department(
    session: Session,
    *,
    actor: User,
    hospital_id: uuid.UUID,
    payload: HospitalDepartmentCreateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[HospitalDepartment, int, int]:
    """Create a hospital department and optionally link a canonical specialty."""
    _require_hospital(session, hospital_id)
    _assert_unique_department_identity(
        session,
        hospital_id=hospital_id,
        name=payload.name,
        code=payload.code,
    )
    if payload.specialty_id is not None:
        _validate_specialty_reference(session, specialty_id=payload.specialty_id)

    department = HospitalDepartment(
        hospital_id=hospital_id,
        specialty_id=payload.specialty_id,
        name=payload.name,
        code=payload.code,
        description=payload.description,
        is_active=True,
        is_demo_data=False,
    )
    session.add(department)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital_id,
        action="DEPARTMENT_CREATED",
        resource_type="hospital_department",
        resource_id=str(department.id),
        outcome="SUCCESS",
        details={
            "hospital_id": str(hospital_id),
            "name": department.name,
            "code": department.code,
            "specialty_id": str(department.specialty_id)
            if department.specialty_id is not None
            else None,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.expire(department)
    return get_hospital_department_detail(
        session,
        hospital_id=hospital_id,
        department_id=department.id,
    )


def update_hospital_department(
    session: Session,
    *,
    actor: User,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    payload: HospitalDepartmentUpdateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[HospitalDepartment, int, int]:
    """Update department attributes or canonical specialty association within its hospital."""
    department = _require_department_in_hospital(
        session,
        hospital_id=hospital_id,
        department_id=department_id,
    )

    fields_set = payload.model_fields_set
    if not fields_set:
        return get_hospital_department_detail(
            session,
            hospital_id=hospital_id,
            department_id=department_id,
        )

    _assert_unique_department_identity(
        session,
        hospital_id=hospital_id,
        name=payload.name if "name" in fields_set else None,
        code=payload.code if "code" in fields_set else None,
        exclude_department_id=department_id,
    )

    if "specialty_id" in fields_set:
        if payload.specialty_id is not None:
            _validate_specialty_reference(
                session,
                specialty_id=payload.specialty_id,
                current_specialty_id=department.specialty_id,
            )
        department.specialty_id = payload.specialty_id

    for field in ("name", "code", "description"):
        if field in fields_set:
            value = getattr(payload, field)
            if field == "name" and value is None:
                raise ValueError("Field 'name' cannot be null.")
            setattr(department, field, value)

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital_id,
        action="DEPARTMENT_UPDATED",
        resource_type="hospital_department",
        resource_id=str(department.id),
        outcome="SUCCESS",
        details={
            "hospital_id": str(hospital_id),
            "updated_fields": sorted(fields_set),
            "specialty_id": str(department.specialty_id)
            if department.specialty_id is not None
            else None,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.expire(department)
    return get_hospital_department_detail(
        session,
        hospital_id=hospital_id,
        department_id=department.id,
    )


def set_hospital_department_active_status(
    session: Session,
    *,
    actor: User,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    is_active: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[HospitalDepartment, int, int]:
    """Activate or deactivate a hospital department while preserving historical links."""
    department = _require_department_in_hospital(
        session,
        hospital_id=hospital_id,
        department_id=department_id,
    )

    department.is_active = is_active
    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital_id,
        action="DEPARTMENT_ACTIVATED" if is_active else "DEPARTMENT_DEACTIVATED",
        resource_type="hospital_department",
        resource_id=str(department.id),
        outcome="SUCCESS",
        details={
            "hospital_id": str(hospital_id),
            "is_active": is_active,
            "name": department.name,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.expire(department)
    return get_hospital_department_detail(
        session,
        hospital_id=hospital_id,
        department_id=department.id,
    )
