"""Super Admin canonical specialty catalog service."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.hospital import HospitalDepartment, Specialty
from app.models.user import User
from app.schemas.specialty import SpecialtyCreateRequest, SpecialtyUpdateRequest
from app.services.audit_service import record_audit_log


class SpecialtyNotFoundError(Exception):
    """Raised when a referenced specialty does not exist."""


class SpecialtyAlreadyExistsError(Exception):
    """Raised when creating or updating a specialty collides on unique code or name."""


class InactiveSpecialtyError(Exception):
    """Raised when attempting to newly link a department to a deactivated specialty."""


def _fetch_specialty_department_counts(
    session: Session,
    specialty_ids: list[uuid.UUID],
) -> dict[uuid.UUID, int]:
    """Return count of hospital departments associated with each specialty ID."""
    if not specialty_ids:
        return {}

    rows = session.execute(
        select(HospitalDepartment.specialty_id, func.count(HospitalDepartment.id))
        .where(HospitalDepartment.specialty_id.in_(specialty_ids))
        .group_by(HospitalDepartment.specialty_id)
    ).all()
    return {sid: int(cnt) for sid, cnt in rows if sid is not None}


def list_specialties(
    session: Session,
    *,
    q: str | None = None,
    category: str | None = None,
    is_active: bool | None = None,
) -> list[tuple[Specialty, int]]:
    """List canonical specialties with optional search and attribute filters."""
    stmt = select(Specialty).order_by(Specialty.name.asc())

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Specialty.name.ilike(pattern),
                Specialty.code.ilike(pattern),
                Specialty.category.ilike(pattern),
                Specialty.description.ilike(pattern),
            )
        )
    if category and category.strip():
        stmt = stmt.where(Specialty.category.ilike(f"%{category.strip()}%"))
    if is_active is not None:
        stmt = stmt.where(Specialty.is_active.is_(is_active))

    specialties = list(session.scalars(stmt).all())
    dept_counts = _fetch_specialty_department_counts(session, [s.id for s in specialties])
    return [(s, dept_counts.get(s.id, 0)) for s in specialties]


def get_specialty_detail(
    session: Session,
    *,
    specialty_id: uuid.UUID,
) -> tuple[Specialty, int]:
    """Fetch a canonical specialty with its linked department count."""
    specialty = session.get(Specialty, specialty_id)
    if specialty is None:
        raise SpecialtyNotFoundError("Specialty not found.")
    dept_counts = _fetch_specialty_department_counts(session, [specialty.id])
    return specialty, dept_counts.get(specialty.id, 0)


def _assert_unique_specialty_identity(
    session: Session,
    *,
    code: str | None,
    name: str | None,
    exclude_specialty_id: uuid.UUID | None = None,
) -> None:
    """Verify code and name do not collide case-insensitively with existing specialties."""
    if code is not None:
        code_stmt = select(Specialty).where(func.lower(Specialty.code) == code.lower())
        if exclude_specialty_id is not None:
            code_stmt = code_stmt.where(Specialty.id != exclude_specialty_id)
        if session.scalar(code_stmt) is not None:
            raise SpecialtyAlreadyExistsError(
                f"A specialty with code '{code}' already exists."
            )

    if name is not None:
        name_stmt = select(Specialty).where(func.lower(Specialty.name) == name.lower())
        if exclude_specialty_id is not None:
            name_stmt = name_stmt.where(Specialty.id != exclude_specialty_id)
        if session.scalar(name_stmt) is not None:
            raise SpecialtyAlreadyExistsError(
                f"A specialty named '{name}' already exists."
            )


def create_specialty(
    session: Session,
    *,
    actor: User,
    payload: SpecialtyCreateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Specialty, int]:
    """Create a canonical medical specialty and record an audit log entry."""
    _assert_unique_specialty_identity(session, code=payload.code, name=payload.name)

    specialty = Specialty(
        code=payload.code,
        name=payload.name,
        category=payload.category,
        description=payload.description,
        is_active=True,
    )
    session.add(specialty)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=None,
        action="SPECIALTY_CREATED",
        resource_type="specialty",
        resource_id=str(specialty.id),
        outcome="SUCCESS",
        details={
            "code": specialty.code,
            "name": specialty.name,
            "category": specialty.category,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(specialty)
    return specialty, 0


def update_specialty(
    session: Session,
    *,
    actor: User,
    specialty_id: uuid.UUID,
    payload: SpecialtyUpdateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Specialty, int]:
    """Update canonical specialty attributes while preserving existing links."""
    specialty = session.get(Specialty, specialty_id)
    if specialty is None:
        raise SpecialtyNotFoundError("Specialty not found.")

    fields_set = payload.model_fields_set
    if not fields_set:
        return get_specialty_detail(session, specialty_id=specialty_id)

    _assert_unique_specialty_identity(
        session,
        code=payload.code if "code" in fields_set else None,
        name=payload.name if "name" in fields_set else None,
        exclude_specialty_id=specialty_id,
    )

    for field in ("code", "name", "category", "description"):
        if field in fields_set:
            value = getattr(payload, field)
            if field in {"code", "name"} and value is None:
                raise ValueError(f"Field '{field}' cannot be null.")
            setattr(specialty, field, value)

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=None,
        action="SPECIALTY_UPDATED",
        resource_type="specialty",
        resource_id=str(specialty.id),
        outcome="SUCCESS",
        details={"updated_fields": sorted(fields_set)},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(specialty)
    return get_specialty_detail(session, specialty_id=specialty.id)


def set_specialty_active_status(
    session: Session,
    *,
    actor: User,
    specialty_id: uuid.UUID,
    is_active: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Specialty, int]:
    """Activate or deactivate a canonical specialty while preserving historical links."""
    specialty = session.get(Specialty, specialty_id)
    if specialty is None:
        raise SpecialtyNotFoundError("Specialty not found.")

    specialty.is_active = is_active
    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=None,
        action="SPECIALTY_ACTIVATED" if is_active else "SPECIALTY_DEACTIVATED",
        resource_type="specialty",
        resource_id=str(specialty.id),
        outcome="SUCCESS",
        details={"is_active": is_active, "code": specialty.code},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(specialty)
    return get_specialty_detail(session, specialty_id=specialty.id)
