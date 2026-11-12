"""User management, Super Admin initialization, and hospital liaison assignment services."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.security import hash_password
from app.models.enums import LiaisonRole, UserRole
from app.models.hospital import Hospital, HospitalDepartment
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.user import CreateLiaisonAssignmentRequest, CreateLiaisonUserRequest
from app.services.audit_service import record_audit_log


class DuplicateSuperAdminError(Exception):
    """Raised when attempting to initialize a Super Admin while one already exists."""


class UserAlreadyExistsError(Exception):
    """Raised when creating a user with an already-registered email."""


class UserNotFoundError(Exception):
    """Raised when a target user does not exist."""


class HospitalNotFoundError(Exception):
    """Raised when a referenced hospital does not exist."""


class DepartmentNotFoundError(Exception):
    """Raised when a referenced department does not belong to the target hospital."""


class AssignmentNotFoundError(Exception):
    """Raised when a referenced liaison assignment does not exist."""


class AssignmentConflictError(Exception):
    """Raised when a duplicate user/hospital/role assignment already exists."""


class SelfDeactivationError(Exception):
    """Raised if a Super Admin attempts to deactivate their own active account."""


def load_user_with_relations(session: Session, user_id: uuid.UUID) -> User | None:
    """Load a User with primary_hospital and liaison_assignments eagerly populated."""
    return session.scalar(
        select(User)
        .options(
            selectinload(User.primary_hospital),
            selectinload(User.liaison_assignments).selectinload(HospitalLiaisonAssignment.hospital),
        )
        .where(User.id == user_id)
    )


def create_initial_super_admin(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Initialize the very first Super Admin account, preventing duplicates."""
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
    )
    return admin


def create_liaison_user(
    session: Session,
    *,
    actor: User,
    payload: CreateLiaisonUserRequest,
) -> User:
    """Create a hospital liaison account and optional initial hospital assignment."""
    normalized_email = payload.email.strip().lower()
    if session.scalar(select(User).where(func.lower(User.email) == normalized_email)) is not None:
        raise UserAlreadyExistsError("A user with this email address already exists.")

    if payload.primary_hospital_id is not None:
        hospital = session.get(Hospital, payload.primary_hospital_id)
        if hospital is None:
            raise HospitalNotFoundError("Referenced hospital was not found.")

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=payload.role,
        phone=payload.phone.strip() if payload.phone else None,
        primary_hospital_id=payload.primary_hospital_id,
        is_active=True,
        is_demo_seed=False,
    )
    session.add(user)
    session.flush()

    if payload.primary_hospital_id is not None and payload.create_primary_assignment:
        mapped_liaison_role = (
            LiaisonRole.REFERRING
            if payload.role == UserRole.REFERRING_LIAISON
            else LiaisonRole.RECEIVING
        )
        session.add(
            HospitalLiaisonAssignment(
                user_id=user.id,
                hospital_id=payload.primary_hospital_id,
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
) -> User:
    """Update a user's primary hospital assignment."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")

    if hospital_id is not None and session.get(Hospital, hospital_id) is None:
        raise HospitalNotFoundError("Target hospital not found.")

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
    )
    session.commit()
    loaded = load_user_with_relations(session, user.id)
    assert loaded is not None
    return loaded


def assign_liaison_responsibility(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    payload: CreateLiaisonAssignmentRequest,
) -> HospitalLiaisonAssignment:
    """Create a hospital liaison responsibility record for an existing user."""
    user = session.get(User, user_id)
    if user is None:
        raise UserNotFoundError("User not found.")
    if user.role == UserRole.SUPER_ADMIN:
        raise ValueError("Super Admin accounts cannot be assigned as hospital liaisons.")

    hospital = session.get(Hospital, payload.hospital_id)
    if hospital is None:
        raise HospitalNotFoundError("Target hospital not found.")

    if payload.department_id is not None:
        dept = session.get(HospitalDepartment, payload.department_id)
        if dept is None or dept.hospital_id != payload.hospital_id:
            raise DepartmentNotFoundError("Department not found in target hospital.")

    existing = session.scalar(
        select(HospitalLiaisonAssignment).where(
            HospitalLiaisonAssignment.user_id == user_id,
            HospitalLiaisonAssignment.hospital_id == payload.hospital_id,
            HospitalLiaisonAssignment.liaison_role == payload.liaison_role,
        )
    )
    if existing is not None:
        raise AssignmentConflictError(
            "User already has this liaison responsibility at the specified hospital."
        )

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
    if user.primary_hospital_id is None:
        user.primary_hospital_id = payload.hospital_id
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
            "liaison_role": payload.liaison_role.value,
        },
    )
    session.commit()
    return session.scalar(
        select(HospitalLiaisonAssignment)
        .options(selectinload(HospitalLiaisonAssignment.hospital))
        .where(HospitalLiaisonAssignment.id == assignment.id)
    )  # type: ignore[return-value]


def set_user_active_status(
    session: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    is_active: bool,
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
) -> HospitalLiaisonAssignment:
    """Activate or deactivate a hospital liaison assignment."""
    assignment = session.get(HospitalLiaisonAssignment, assignment_id)
    if assignment is None:
        raise AssignmentNotFoundError("Liaison assignment not found.")

    assignment.is_active = is_active
    record_audit_log(
        session,
        actor_user_id=actor.id,
        hospital_id=assignment.hospital_id,
        action="LIAISON_ASSIGNMENT_ACTIVATED" if is_active else "LIAISON_ASSIGNMENT_DEACTIVATED",
        resource_type="hospital_liaison_assignment",
        resource_id=str(assignment.id),
        outcome="SUCCESS",
        details={"is_active": is_active},
    )
    session.commit()
    return session.scalar(
        select(HospitalLiaisonAssignment)
        .options(selectinload(HospitalLiaisonAssignment.hospital))
        .where(HospitalLiaisonAssignment.id == assignment.id)
    )  # type: ignore[return-value]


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
