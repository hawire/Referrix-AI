"""Super Admin hospital management service (registration, search, update, activation)."""

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.enums import DataOrigin
from app.models.hospital import Hospital, HospitalDepartment
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.hospital import HospitalCreateRequest, HospitalUpdateRequest
from app.services.audit_service import record_audit_log
from app.services.user_service import HospitalNotFoundError


class HospitalAlreadyExistsError(Exception):
    """Raised when registering or renaming a hospital collides on unique code or name."""


def _fetch_hospital_counts(
    session: Session,
    hospital_ids: list[uuid.UUID],
) -> tuple[dict[uuid.UUID, int], dict[uuid.UUID, int]]:
    """Return department counts and active liaison assignment counts keyed by hospital_id."""
    if not hospital_ids:
        return {}, {}

    dept_rows = session.execute(
        select(HospitalDepartment.hospital_id, func.count(HospitalDepartment.id))
        .where(HospitalDepartment.hospital_id.in_(hospital_ids))
        .group_by(HospitalDepartment.hospital_id)
    ).all()
    dept_counts = {hid: int(cnt) for hid, cnt in dept_rows}

    liaison_rows = session.execute(
        select(
            HospitalLiaisonAssignment.hospital_id,
            func.count(func.distinct(HospitalLiaisonAssignment.user_id)),
        )
        .join(User, User.id == HospitalLiaisonAssignment.user_id)
        .where(
            HospitalLiaisonAssignment.hospital_id.in_(hospital_ids),
            HospitalLiaisonAssignment.is_active.is_(True),
            User.is_active.is_(True),
        )
        .group_by(HospitalLiaisonAssignment.hospital_id)
    ).all()
    liaison_counts = {hid: int(cnt) for hid, cnt in liaison_rows}

    return dept_counts, liaison_counts


def list_hospitals(
    session: Session,
    *,
    q: str | None = None,
    city: str | None = None,
    region: str | None = None,
    is_active: bool | None = None,
    data_origin: DataOrigin | None = None,
) -> list[tuple[Hospital, int, int]]:
    """List registered hospitals with optional search and attribute filters."""
    stmt = select(Hospital).order_by(Hospital.name.asc())

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Hospital.name.ilike(pattern),
                Hospital.code.ilike(pattern),
                Hospital.city.ilike(pattern),
                Hospital.region.ilike(pattern),
            )
        )
    if city and city.strip():
        stmt = stmt.where(Hospital.city.ilike(f"%{city.strip()}%"))
    if region and region.strip():
        stmt = stmt.where(Hospital.region.ilike(f"%{region.strip()}%"))
    if is_active is not None:
        stmt = stmt.where(Hospital.is_active.is_(is_active))
    if data_origin is not None:
        stmt = stmt.where(Hospital.data_origin == data_origin)

    hospitals = list(session.scalars(stmt).all())
    dept_counts, liaison_counts = _fetch_hospital_counts(session, [h.id for h in hospitals])
    return [
        (h, dept_counts.get(h.id, 0), liaison_counts.get(h.id, 0))
        for h in hospitals
    ]


def get_hospital_detail(session: Session, *, hospital_id: uuid.UUID) -> tuple[Hospital, int, int]:
    """Fetch a single hospital with department and active liaison counts."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Hospital not found.")
    dept_counts, liaison_counts = _fetch_hospital_counts(session, [hospital.id])
    return hospital, dept_counts.get(hospital.id, 0), liaison_counts.get(hospital.id, 0)


def _assert_unique_hospital_identity(
    session: Session,
    *,
    code: str | None,
    name: str | None,
    exclude_hospital_id: uuid.UUID | None = None,
) -> None:
    """Verify code and name do not collide case-insensitively with existing hospitals."""
    if code is not None:
        code_stmt = select(Hospital).where(func.lower(Hospital.code) == code.lower())
        if exclude_hospital_id is not None:
            code_stmt = code_stmt.where(Hospital.id != exclude_hospital_id)
        if session.scalar(code_stmt) is not None:
            raise HospitalAlreadyExistsError(
                f"A hospital with code '{code}' already exists."
            )

    if name is not None:
        name_stmt = select(Hospital).where(func.lower(Hospital.name) == name.lower())
        if exclude_hospital_id is not None:
            name_stmt = name_stmt.where(Hospital.id != exclude_hospital_id)
        if session.scalar(name_stmt) is not None:
            raise HospitalAlreadyExistsError(
                f"A hospital named '{name}' already exists."
            )


def create_hospital(
    session: Session,
    *,
    actor: User,
    payload: HospitalCreateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Hospital, int, int]:
    """Register a new hospital facility and record an audit log entry."""
    _assert_unique_hospital_identity(session, code=payload.code, name=payload.name)

    hospital = Hospital(
        code=payload.code,
        name=payload.name,
        city=payload.city,
        region=payload.region,
        country=payload.country,
        address=payload.address,
        facility_level=payload.facility_level,
        contact_phone=payload.contact_phone,
        contact_email=str(payload.contact_email).lower() if payload.contact_email else None,
        is_active=True,
        is_demo_seed=False,
        data_origin=DataOrigin.ADMIN_REGISTERED,
        notes=payload.notes,
    )
    session.add(hospital)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital.id,
        action="HOSPITAL_CREATED",
        resource_type="hospital",
        resource_id=str(hospital.id),
        outcome="SUCCESS",
        details={"code": hospital.code, "name": hospital.name, "city": hospital.city},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.refresh(hospital)
    return hospital, 0, 0


def update_hospital(
    session: Session,
    *,
    actor: User,
    hospital_id: uuid.UUID,
    payload: HospitalUpdateRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Hospital, int, int]:
    """Update registered hospital metadata while preserving provenance and referral history."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Hospital not found.")

    fields_set = payload.model_fields_set
    if not fields_set:
        return get_hospital_detail(session, hospital_id=hospital_id)

    new_code = payload.code if "code" in fields_set else None
    new_name = payload.name if "name" in fields_set else None
    _assert_unique_hospital_identity(
        session,
        code=new_code,
        name=new_name,
        exclude_hospital_id=hospital_id,
    )

    updatable_fields = (
        "code",
        "name",
        "city",
        "region",
        "country",
        "address",
        "facility_level",
        "contact_phone",
        "notes",
    )
    for field in updatable_fields:
        if field in fields_set:
            value = getattr(payload, field)
            if field in {"code", "name", "city", "country"} and value is None:
                raise ValueError(f"Field '{field}' cannot be null.")
            setattr(hospital, field, value)

    if "contact_email" in fields_set:
        hospital.contact_email = (
            str(payload.contact_email).lower() if payload.contact_email else None
        )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital.id,
        action="HOSPITAL_UPDATED",
        resource_type="hospital",
        resource_id=str(hospital.id),
        outcome="SUCCESS",
        details={"updated_fields": sorted(fields_set)},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    return get_hospital_detail(session, hospital_id=hospital.id)


def set_hospital_active_status(
    session: Session,
    *,
    actor: User,
    hospital_id: uuid.UUID,
    is_active: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> tuple[Hospital, int, int]:
    """Activate or deactivate a hospital while preserving all historical data."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Hospital not found.")

    hospital.is_active = is_active
    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital.id,
        action="HOSPITAL_ACTIVATED" if is_active else "HOSPITAL_DEACTIVATED",
        resource_type="hospital",
        resource_id=str(hospital.id),
        outcome="SUCCESS",
        details={"is_active": is_active, "code": hospital.code},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    return get_hospital_detail(session, hospital_id=hospital.id)
