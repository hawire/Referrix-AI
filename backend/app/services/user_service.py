"""User management, Super Admin initialization, and hospital liaison assignment services."""

import uuid

from sqlalchemy import and_, exists, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.security import hash_password
from app.models.enums import LiaisonRole, UserRole
from app.models.hospital import Hospital, HospitalDepartment
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.user import (
    CreateLiaisonAssignmentRequest,
    CreateLiaisonUserRequest,
    UpdateLiaisonAssignmentRequest,
    UpdateLiaisonUserRequest,
)
from app.services.audit_service import record_audit_log


class DuplicateSuperAdminError(Exception):
    """Raised when attempting to initialize a Super Admin while one already exists."""


class UserAlreadyExistsError(Exception):
    """Raised when creating or updating a user with an already-registered email."""


class UserNotFoundError(Exception):
    """Raised when a target user does not exist."""


class HospitalNotFoundError(Exception):
    """Raised when a referenced hospital does not exist."""


class InactiveHospitalError(Exception):
    """Raised when attempting to create or activate a liaison assignment for an inactive hospital."""


class DepartmentNotFoundError(Exception):
    """Raised when a referenced department does not exist or does not belong to the target hospital."""


class InactiveDepartmentError(Exception):
    """Raised when attempting to attach a new or updated active assignment to an inactive department."""


class AssignmentNotFoundError(Exception):
    """Raised when a referenced liaison assignment does not exist."""


class AssignmentConflictError(Exception):
    """Raised when a duplicate user/hospital/role assignment already exists."""


class SelfDeactivationError(Exception):
    """Raised if a Super Admin attempts to deactivate their own active account."""


class RoleModificationNotAllowedError(Exception):
    """Raised when an operation attempts an invalid Super Admin role/account modification."""


def _user_eager_options():
    """Return SQLAlchemy loader options for user profile and assignment relationships."""
    return (
        selectinload(User.primary_hospital),
        selectinload(User.liaison_assignments).selectinload(HospitalLiaisonAssignment.hospital),
        selectinload(User.liaison_assignments).selectinload(HospitalLiaisonAssignment.department),
    )


def _load_assignment_with_relations(
    session: Session,
    assignment_id: uuid.UUID,
) -> HospitalLiaisonAssignment:
    """Load a HospitalLiaisonAssignment with hospital and department eagerly populated."""
    assignment = session.scalar(
        select(HospitalLiaisonAssignment)
        .options(
            selectinload(HospitalLiaisonAssignment.hospital),
            selectinload(HospitalLiaisonAssignment.department),
        )
        .where(HospitalLiaisonAssignment.id == assignment_id)
    )
    if assignment is None:
        raise AssignmentNotFoundError("Liaison assignment not found.")
    return assignment


def _default_liaison_role_for_user(role: UserRole) -> LiaisonRole:
    """Map a user's liaison account role to the matching assignment liaison_role."""
    return (
        LiaisonRole.REFERRING
        if role == UserRole.REFERRING_LIAISON
        else LiaisonRole.RECEIVING
    )


def _require_target_hospital(
    session: Session,
    hospital_id: uuid.UUID,
    *,
    require_active: bool = False,
) -> Hospital:
    """Fetch a registered hospital and optionally enforce active status."""
    hospital = session.get(Hospital, hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Target hospital not found.")
    if require_active and not hospital.is_active:
        raise InactiveHospitalError(
            "Inactive hospitals cannot receive new active liaison assignments."
        )
    return hospital


def _require_target_department(
    session: Session,
    *,
    hospital_id: uuid.UUID,
    department_id: uuid.UUID,
    require_active: bool = False,
) -> HospitalDepartment:
    """Validate department existence, hospital ownership, and optional active status."""
    dept = session.get(HospitalDepartment, department_id)
    if dept is None or dept.hospital_id != hospital_id:
        raise DepartmentNotFoundError("Selected department does not belong to the target hospital.")
    if require_active and not dept.is_active:
        raise InactiveDepartmentError(
            "Inactive departments cannot receive new or updated active liaison assignments."
        )
    return dept


def _clear_other_primary_assignments(
    session: Session,
    *,
    user_id: uuid.UUID,
    keep_assignment_id: uuid.UUID | None = None,
) -> None:
    """Clear is_primary on all other liaison assignments owned by a user."""
    stmt = select(HospitalLiaisonAssignment).where(
        HospitalLiaisonAssignment.user_id == user_id,
        HospitalLiaisonAssignment.is_primary.is_(True),
    )
    if keep_assignment_id is not None:
        stmt = stmt.where(HospitalLiaisonAssignment.id != keep_assignment_id)

    for other in session.scalars(stmt).all():
        other.is_primary = False


def _sync_primary_hospital_after_assignment_demotion(
    session: Session,
    *,
    user: User,
    previous_hospital_id: uuid.UUID,
    exclude_assignment_id: uuid.UUID | None = None,
) -> None:
    """Keep user.primary_hospital_id consistent when a primary assignment is demoted or deactivated."""
    if user.primary_hospital_id != previous_hospital_id:
        return

    session.flush()
    stmt = select(HospitalLiaisonAssignment).where(
        HospitalLiaisonAssignment.user_id == user.id,
        HospitalLiaisonAssignment.is_active.is_(True),
        HospitalLiaisonAssignment.is_primary.is_(True),
    )
    if exclude_assignment_id is not None:
        stmt = stmt.where(HospitalLiaisonAssignment.id != exclude_assignment_id)

    remaining_primary = session.scalar(stmt)
    user.primary_hospital_id = (
        remaining_primary.hospital_id if remaining_primary is not None else None
    )


def load_user_with_relations(session: Session, user_id: uuid.UUID) -> User | None:
    """Load a User with primary_hospital and liaison_assignments eagerly populated."""
    return session.scalar(
        select(User).options(*_user_eager_options()).where(User.id == user_id)
    )


def list_users_filtered(
    session: Session,
    *,
    q: str | None = None,
    role: UserRole | None = None,
    is_active: bool | None = None,
    hospital_id: uuid.UUID | None = None,
    liaisons_only: bool = False,
    include_inactive_assignments: bool = False,
) -> list[User]:
    """List platform users or liaisons with search, role, status, and hospital filters."""
    stmt = select(User).options(*_user_eager_options()).order_by(User.created_at.desc())

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
    if liaisons_only:
        stmt = stmt.where(
            User.role.in_([UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON])
        )
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if hospital_id is not None:
        assignment_conditions = [
            HospitalLiaisonAssignment.user_id == User.id,
            HospitalLiaisonAssignment.hospital_id == hospital_id,
        ]
        if not include_inactive_assignments:
            assignment_conditions.append(HospitalLiaisonAssignment.is_active.is_(True))
        matching_assignment = exists().where(*assignment_conditions)

        if include_inactive_assignments:
            stmt = stmt.where(
                or_(User.primary_hospital_id == hospital_id, matching_assignment)
            )
        else:
            revoked_assignment = exists().where(
                HospitalLiaisonAssignment.user_id == User.id,
                HospitalLiaisonAssignment.hospital_id == hospital_id,
                HospitalLiaisonAssignment.is_active.is_(False),
            )
            stmt = stmt.where(
                or_(
                    matching_assignment,
                    and_(User.primary_hospital_id == hospital_id, ~revoked_assignment),
                )
            )

    return list(session.scalars(stmt).all())


def get_user_detail(session: Session, *, user_id: uuid.UUID) -> User:
    """Return a single user profile with primary hospital and liaison assignments."""
    user = load_user_with_relations(session, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")
    return user


_SUPER_ADMIN_INIT_LOCK_KEY = 7483920154829103


def create_initial_super_admin(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Initialize the very first Super Admin account atomically, preventing duplicates."""
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        # Serialize concurrent bootstrap transactions cleanly across pooled/multi-worker requests.
        session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": _SUPER_ADMIN_INIT_LOCK_KEY},
        )

    existing_super_admin = session.scalar(
        select(User).where(User.role == UserRole.SUPER_ADMIN)
    )
    if existing_super_admin is not None:
        raise DuplicateSuperAdminError(
            "A Super Admin account already exists. Duplicate initialization prevented."
        )

    normalized_email = email.strip().lower()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("A valid email address is required.")

    cleaned_name = full_name.strip()
    if len(cleaned_name) < 2:
        raise ValueError("Full name must be at least 2 characters.")

    if len(password) < 10:
        raise ValueError("Super Admin password must be at least 10 characters.")

    existing_email_user = session.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    if existing_email_user is not None:
        raise UserAlreadyExistsError(f"Email {normalized_email} is already registered.")

    admin = User(
        email=normalized_email,
        full_name=cleaned_name,
        hashed_password=hash_password(password),
        role=UserRole.SUPER_ADMIN,
        primary_hospital_id=None,
        is_active=True,
        is_demo_seed=False,
    )
    session.add(admin)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=admin.id,
        action="SUPER_ADMIN_INITIALIZED",
        resource_type="user",
        resource_id=str(admin.id),
        outcome="SUCCESS",
        details={"email": admin.email},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    return admin


def create_liaison_user(
    session: Session,
    *,
    actor: User,
    payload: CreateLiaisonUserRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Create a hospital liaison account and optional initial hospital/department assignment."""
    normalized_email = payload.email.strip().lower()
    if session.scalar(select(User).where(func.lower(User.email) == normalized_email)) is not None:
        raise UserAlreadyExistsError("A user with this email address already exists.")

    if payload.primary_hospital_id is not None:
        _require_target_hospital(
            session,
            payload.primary_hospital_id,
            require_active=True,
        )
        if payload.primary_department_id is not None:
            _require_target_department(
                session,
                hospital_id=payload.primary_hospital_id,
                department_id=payload.primary_department_id,
                require_active=True,
            )

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        phone=payload.phone,
        primary_hospital_id=payload.primary_hospital_id,
        is_active=True,
        is_demo_seed=False,
    )
    session.add(user)
    session.flush()

    if payload.primary_hospital_id is not None and payload.create_primary_assignment:
        mapped_liaison_role = _default_liaison_role_for_user(payload.role)
        session.add(
            HospitalLiaisonAssignment(
                user_id=user.id,
                hospital_id=payload.primary_hospital_id,
                department_id=payload.primary_department_id,
                liaison_role=mapped_liaison_role,
                is_primary=True,
                is_active=True,
                assigned_by_user_id=actor.id,
            )
        )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=payload.primary_hospital_id,
        action="USER_CREATED",
        resource_type="user",
        resource_id=str(user.id),
        outcome="SUCCESS",
        details={"email": user.email, "role": user.role.value},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded = load_user_with_relations(session, user.id)
    assert loaded is not None
    return loaded


def update_liaison_user(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    payload: UpdateLiaisonUserRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Update a liaison account's profile details and/or non-admin liaison role."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")

    if user.role == UserRole.SUPER_ADMIN:
        raise RoleModificationNotAllowedError(
            "Super Admin accounts cannot be modified through liaison management endpoints."
        )

    fields_set = payload.model_fields_set
    if not fields_set:
        loaded = load_user_with_relations(session, user.id)
        assert loaded is not None
        return loaded

    audit_details: dict[str, object] = {"updated_fields": sorted(fields_set)}

    if "email" in fields_set:
        if payload.email is None:
            raise ValueError("Field 'email' cannot be null.")
        normalized_email = str(payload.email).strip().lower()
        existing = session.scalar(
            select(User).where(
                func.lower(User.email) == normalized_email,
                User.id != user.id,
            )
        )
        if existing is not None:
            raise UserAlreadyExistsError("A user with this email address already exists.")
        audit_details["previous_email"] = user.email
        audit_details["email"] = normalized_email
        user.email = normalized_email

    if "full_name" in fields_set:
        if payload.full_name is None:
            raise ValueError("Field 'full_name' cannot be null.")
        user.full_name = payload.full_name

    if "phone" in fields_set:
        user.phone = payload.phone

    if "role" in fields_set:
        if payload.role is None:
            raise ValueError("Field 'role' cannot be null.")
        if payload.role not in (UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON):
            raise RoleModificationNotAllowedError(
                "Privilege escalation is forbidden: only liaison roles may be assigned."
            )
        audit_details["previous_role"] = user.role.value
        audit_details["new_role"] = payload.role.value
        user.role = payload.role

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=user.primary_hospital_id,
        action="USER_UPDATED",
        resource_type="user",
        resource_id=str(user.id),
        outcome="SUCCESS",
        details=audit_details,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded = load_user_with_relations(session, user.id)
    assert loaded is not None
    return loaded


def assign_user_to_hospital(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    hospital_id: uuid.UUID | None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Set or clear a liaison's primary hospital while keeping primary assignments consistent."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")

    if user.role == UserRole.SUPER_ADMIN and hospital_id is not None:
        raise ValueError("Super Admin accounts cannot be assigned to a hospital.")

    if hospital_id is None:
        _clear_other_primary_assignments(session, user_id=user.id)
        user.primary_hospital_id = None
    else:
        _require_target_hospital(session, hospital_id, require_active=True)
        existing_at_hospital = list(
            session.scalars(
                select(HospitalLiaisonAssignment)
                .where(
                    HospitalLiaisonAssignment.user_id == user.id,
                    HospitalLiaisonAssignment.hospital_id == hospital_id,
                )
                .order_by(HospitalLiaisonAssignment.is_active.desc(), HospitalLiaisonAssignment.assigned_at.desc())
            ).all()
        )
        active_matches = [a for a in existing_at_hospital if a.is_active]

        if active_matches:
            preferred_role = _default_liaison_role_for_user(user.role)
            chosen = next(
                (a for a in active_matches if a.liaison_role == preferred_role),
                active_matches[0],
            )
            _clear_other_primary_assignments(
                session,
                user_id=user.id,
                keep_assignment_id=chosen.id,
            )
            chosen.is_primary = True
        else:
            mapped_role = _default_liaison_role_for_user(user.role)
            revoked_match = next(
                (a for a in existing_at_hospital if a.liaison_role == mapped_role),
                None,
            )
            if revoked_match is not None:
                raise AssignmentConflictError(
                    "Target hospital has an inactive assignment for this user; reactivate or update that assignment instead."
                )
            _clear_other_primary_assignments(session, user_id=user.id)
            session.add(
                HospitalLiaisonAssignment(
                    user_id=user.id,
                    hospital_id=hospital_id,
                    liaison_role=mapped_role,
                    is_primary=True,
                    is_active=True,
                    assigned_by_user_id=actor.id,
                )
            )
        user.primary_hospital_id = hospital_id

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=hospital_id,
        action="USER_HOSPITAL_ASSIGNED",
        resource_type="user",
        resource_id=str(user.id),
        outcome="SUCCESS",
        details={"hospital_id": str(hospital_id) if hospital_id else None},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded = load_user_with_relations(session, user.id)
    assert loaded is not None
    return loaded


def list_user_assignments(
    session: Session,
    *,
    user_id: uuid.UUID,
    is_active: bool | None = None,
    hospital_id: uuid.UUID | None = None,
) -> list[HospitalLiaisonAssignment]:
    """Retrieve a user's full hospital liaison assignment history with optional filters."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")

    stmt = (
        select(HospitalLiaisonAssignment)
        .options(
            selectinload(HospitalLiaisonAssignment.hospital),
            selectinload(HospitalLiaisonAssignment.department),
        )
        .where(HospitalLiaisonAssignment.user_id == user_id)
        .order_by(
            HospitalLiaisonAssignment.is_active.desc(),
            HospitalLiaisonAssignment.is_primary.desc(),
            HospitalLiaisonAssignment.assigned_at.desc(),
        )
    )
    if is_active is not None:
        stmt = stmt.where(HospitalLiaisonAssignment.is_active.is_(is_active))
    if hospital_id is not None:
        stmt = stmt.where(HospitalLiaisonAssignment.hospital_id == hospital_id)

    return list(session.scalars(stmt).all())


def assign_liaison_responsibility(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    payload: CreateLiaisonAssignmentRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalLiaisonAssignment:
    """Create a hospital liaison responsibility record for an existing liaison user."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")
    if user.role == UserRole.SUPER_ADMIN:
        raise ValueError("Super Admin accounts cannot be assigned as hospital liaisons.")

    _require_target_hospital(session, payload.hospital_id, require_active=True)

    if payload.department_id is not None:
        _require_target_department(
            session,
            hospital_id=payload.hospital_id,
            department_id=payload.department_id,
            require_active=True,
        )

    existing = session.scalar(
        select(HospitalLiaisonAssignment).where(
            HospitalLiaisonAssignment.user_id == user_id,
            HospitalLiaisonAssignment.hospital_id == payload.hospital_id,
            HospitalLiaisonAssignment.liaison_role == payload.liaison_role,
        )
    )
    if existing is not None:
        if existing.is_active:
            raise AssignmentConflictError(
                "User already has an active liaison assignment for this hospital and responsibility."
            )
        raise AssignmentConflictError(
            "An inactive assignment record already exists for this hospital and responsibility; update or reactivate the existing assignment instead."
        )

    if payload.is_primary:
        _clear_other_primary_assignments(session, user_id=user_id)
        user.primary_hospital_id = payload.hospital_id

    assignment = HospitalLiaisonAssignment(
        user_id=user_id,
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        liaison_role=payload.liaison_role,
        is_primary=payload.is_primary,
        is_active=True,
        assigned_by_user_id=actor.id,
    )
    session.add(assignment)
    session.flush()

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=payload.hospital_id,
        action="LIAISON_ASSIGNMENT_CREATED",
        resource_type="hospital_liaison_assignment",
        resource_id=str(assignment.id),
        outcome="SUCCESS",
        details={
            "user_id": str(user_id),
            "hospital_id": str(payload.hospital_id),
            "department_id": str(payload.department_id) if payload.department_id else None,
            "liaison_role": payload.liaison_role.value,
            "is_primary": payload.is_primary,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    return _load_assignment_with_relations(session, assignment.id)


def update_liaison_assignment(
    session: Session,
    *,
    actor: User,
    assignment_id: uuid.UUID,
    payload: UpdateLiaisonAssignmentRequest,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalLiaisonAssignment:
    """Update hospital, department, role, primary flag, or status of an existing assignment."""
    assignment = session.get(HospitalLiaisonAssignment, assignment_id)
    if assignment is None:
        raise AssignmentNotFoundError("Liaison assignment not found.")

    user = session.get(User, assignment.user_id)
    assert user is not None

    fields_set = payload.model_fields_set
    if not fields_set:
        return _load_assignment_with_relations(session, assignment.id)

    previous_hospital_id = assignment.hospital_id
    was_primary = assignment.is_primary
    was_active = assignment.is_active

    target_hospital_id = (
        payload.hospital_id if "hospital_id" in fields_set and payload.hospital_id is not None else assignment.hospital_id
    )
    target_department_id = (
        payload.department_id if "department_id" in fields_set else assignment.department_id
    )
    target_liaison_role = (
        payload.liaison_role
        if "liaison_role" in fields_set and payload.liaison_role is not None
        else assignment.liaison_role
    )
    target_is_active = (
        payload.is_active if "is_active" in fields_set and payload.is_active is not None else assignment.is_active
    )

    if "is_primary" in fields_set and payload.is_primary is not None:
        target_is_primary = payload.is_primary
    elif not target_is_active:
        target_is_primary = False
    else:
        target_is_primary = assignment.is_primary

    if target_is_primary and not target_is_active:
        raise ValueError("Cannot mark an inactive assignment as primary without activating it.")

    require_hospital_active = target_is_active and (
        target_hospital_id != previous_hospital_id
        or (not was_active and target_is_active)
        or ("is_primary" in fields_set and target_is_primary)
    )
    _require_target_hospital(
        session,
        target_hospital_id,
        require_active=require_hospital_active,
    )

    if target_department_id is not None:
        require_dept_active = target_is_active and (
            "department_id" in fields_set
            or target_hospital_id != previous_hospital_id
            or (not was_active and target_is_active)
        )
        _require_target_department(
            session,
            hospital_id=target_hospital_id,
            department_id=target_department_id,
            require_active=require_dept_active,
        )

    if target_hospital_id != previous_hospital_id or target_liaison_role != assignment.liaison_role:
        conflict = session.scalar(
            select(HospitalLiaisonAssignment).where(
                HospitalLiaisonAssignment.user_id == assignment.user_id,
                HospitalLiaisonAssignment.hospital_id == target_hospital_id,
                HospitalLiaisonAssignment.liaison_role == target_liaison_role,
                HospitalLiaisonAssignment.id != assignment.id,
            )
        )
        if conflict is not None:
            raise AssignmentConflictError(
                "User already has a liaison assignment for the target hospital and responsibility."
            )

    assignment.hospital_id = target_hospital_id
    assignment.department_id = target_department_id
    assignment.liaison_role = target_liaison_role
    assignment.is_active = target_is_active
    assignment.is_primary = target_is_primary

    if target_is_primary and target_is_active:
        _clear_other_primary_assignments(
            session,
            user_id=user.id,
            keep_assignment_id=assignment.id,
        )
        user.primary_hospital_id = target_hospital_id
    elif was_primary:
        _sync_primary_hospital_after_assignment_demotion(
            session,
            user=user,
            previous_hospital_id=previous_hospital_id,
            exclude_assignment_id=assignment.id,
        )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=target_hospital_id,
        action="LIAISON_ASSIGNMENT_UPDATED",
        resource_type="hospital_liaison_assignment",
        resource_id=str(assignment.id),
        outcome="SUCCESS",
        details={
            "user_id": str(user.id),
            "updated_fields": sorted(fields_set),
            "hospital_id": str(target_hospital_id),
            "department_id": str(target_department_id) if target_department_id else None,
            "liaison_role": target_liaison_role.value,
            "is_primary": target_is_primary,
            "is_active": target_is_active,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.expire(assignment)
    return _load_assignment_with_relations(session, assignment.id)


def set_user_active_status(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    is_active: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> User:
    """Activate or deactivate a user account (blocking self-deactivation)."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")

    if actor.id == user.id and not is_active:
        raise SelfDeactivationError("Super Admin cannot deactivate their own active account.")

    user.is_active = is_active
    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=user.primary_hospital_id,
        action="USER_ACTIVATED" if is_active else "USER_DEACTIVATED",
        resource_type="user",
        resource_id=str(user.id),
        outcome="SUCCESS",
        details={"is_active": is_active},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    loaded = load_user_with_relations(session, user.id)
    assert loaded is not None
    return loaded


def set_assignment_active_status(
    session: Session,
    *,
    actor: User,
    assignment_id: uuid.UUID,
    is_active: bool,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> HospitalLiaisonAssignment:
    """Activate or deactivate a hospital liaison assignment while maintaining consistency."""
    assignment = session.get(HospitalLiaisonAssignment, assignment_id)
    if assignment is None:
        raise AssignmentNotFoundError("Liaison assignment not found.")

    user = session.get(User, assignment.user_id)
    assert user is not None

    if is_active:
        _require_target_hospital(session, assignment.hospital_id, require_active=True)
        if assignment.department_id is not None:
            _require_target_department(
                session,
                hospital_id=assignment.hospital_id,
                department_id=assignment.department_id,
                require_active=True,
            )
        assignment.is_active = True
    else:
        previous_hospital_id = assignment.hospital_id
        was_primary = assignment.is_primary
        assignment.is_active = False
        assignment.is_primary = False
        if was_primary:
            _sync_primary_hospital_after_assignment_demotion(
                session,
                user=user,
                previous_hospital_id=previous_hospital_id,
                exclude_assignment_id=assignment.id,
            )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=assignment.hospital_id,
        action="LIAISON_ASSIGNMENT_ACTIVATED" if is_active else "LIAISON_ASSIGNMENT_DEACTIVATED",
        resource_type="hospital_liaison_assignment",
        resource_id=str(assignment.id),
        outcome="SUCCESS",
        details={"user_id": str(user.id), "is_active": is_active},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    session.commit()
    session.expire(assignment)
    return _load_assignment_with_relations(session, assignment.id)


def get_accessible_hospital_ids(session: Session, user: User) -> set[uuid.UUID]:
    """Return active hospital UUIDs a liaison user is actively authorized to access.

    Deactivated liaison assignments revoke access to that hospital even if
    `primary_hospital_id` still points to it, and inactive hospitals are excluded
    from liaison scope.
    """
    assignments = session.execute(
        select(
            HospitalLiaisonAssignment.hospital_id,
            HospitalLiaisonAssignment.is_active,
        )
        .join(Hospital, Hospital.id == HospitalLiaisonAssignment.hospital_id)
        .where(
            HospitalLiaisonAssignment.user_id == user.id,
            Hospital.is_active.is_(True),
        )
    ).all()

    active_assigned_ids = {hospital_id for hospital_id, is_active in assignments if is_active}
    revoked_assigned_ids = {
        hospital_id
        for hospital_id, is_active in assignments
        if not is_active and hospital_id not in active_assigned_ids
    }

    hospital_ids = set(active_assigned_ids)
    if (
        user.primary_hospital_id is not None
        and user.primary_hospital_id not in revoked_assigned_ids
    ):
        primary_is_active = session.scalar(
            select(Hospital.is_active).where(Hospital.id == user.primary_hospital_id)
        )
        if primary_is_active:
            hospital_ids.add(user.primary_hospital_id)

    return hospital_ids
