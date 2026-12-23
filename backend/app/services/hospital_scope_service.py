"""Shared active hospital scope authorization helpers for dual-capability liaison services."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import LiaisonRole, UserRole
from app.models.hospital import Hospital
from app.models.user import HospitalLiaisonAssignment, User

LIAISON_USER_ROLES: frozenset[UserRole] = frozenset(
    {UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON}
)


class LiaisonScopeForbiddenError(Exception):
    """Raised when a caller is not an active liaison or lacks an active hospital assignment."""


def ensure_liaison_user(user: User) -> None:
    """Ensure the authenticated account is a hospital liaison (never Super Admin)."""
    if user.role not in LIAISON_USER_ROLES:
        raise LiaisonScopeForbiddenError(
            "Only authorized hospital liaisons may access this workspace."
        )


def expected_liaison_role_for_user(user: User) -> LiaisonRole:
    """Return the legacy/primary LiaisonRole hint for backward-compatible list defaults."""
    ensure_liaison_user(user)
    if user.role == UserRole.RECEIVING_LIAISON:
        return LiaisonRole.RECEIVING
    return LiaisonRole.REFERRING


def list_active_liaison_assignments(
    session: Session,
    *,
    user: User,
    preferred_role: LiaisonRole | None = None,
) -> list[HospitalLiaisonAssignment]:
    """Return active hospital assignments on active hospitals, deduplicated per hospital.

    Every active liaison holds both referring and receiving capabilities at each
    hospital where they hold an active assignment. When a user has multiple active
    rows at the same hospital (e.g., both REFERRING and RECEIVING), one canonical
    assignment per hospital is returned (preferring primary, then preferred_role).
    """
    ensure_liaison_user(user)
    stmt = (
        select(HospitalLiaisonAssignment)
        .join(Hospital, Hospital.id == HospitalLiaisonAssignment.hospital_id)
        .options(
            selectinload(HospitalLiaisonAssignment.hospital),
            selectinload(HospitalLiaisonAssignment.department),
        )
        .where(
            HospitalLiaisonAssignment.user_id == user.id,
            HospitalLiaisonAssignment.is_active.is_(True),
            Hospital.is_active.is_(True),
        )
        .order_by(
            HospitalLiaisonAssignment.is_primary.desc(),
            Hospital.name.asc(),
            HospitalLiaisonAssignment.assigned_at.desc(),
        )
    )
    rows = list(session.scalars(stmt).all())
    if not rows:
        return []

    selected_by_hospital: dict[uuid.UUID, HospitalLiaisonAssignment] = {}
    for assignment in rows:
        existing = selected_by_hospital.get(assignment.hospital_id)
        if existing is None:
            selected_by_hospital[assignment.hospital_id] = assignment
            continue
        if assignment.is_primary and not existing.is_primary:
            selected_by_hospital[assignment.hospital_id] = assignment
        elif (
            preferred_role is not None
            and assignment.is_primary == existing.is_primary
            and assignment.liaison_role == preferred_role
            and existing.liaison_role != preferred_role
        ):
            selected_by_hospital[assignment.hospital_id] = assignment

    return list(selected_by_hospital.values())


def list_active_liaison_hospital_ids(session: Session, *, user: User) -> set[uuid.UUID]:
    """Return the set of active hospital UUIDs authorized for the liaison user."""
    return {a.hospital_id for a in list_active_liaison_assignments(session, user=user)}


def list_active_role_assignments(
    session: Session,
    *,
    user: User,
    required_role: LiaisonRole | None = None,
) -> list[HospitalLiaisonAssignment]:
    """Return active hospital assignments for any capability (deduplicated per hospital)."""
    return list_active_liaison_assignments(session, user=user, preferred_role=required_role)


def resolve_authorized_hospital_scope(
    session: Session,
    *,
    user: User,
    required_role: LiaisonRole | None = None,
    requested_hospital_id: uuid.UUID | None = None,
) -> tuple[Hospital, list[HospitalLiaisonAssignment]]:
    """Enforce active hospital assignment isolation and select target hospital."""
    active_assignments = list_active_liaison_assignments(
        session,
        user=user,
        preferred_role=required_role,
    )
    if not active_assignments:
        raise LiaisonScopeForbiddenError(
            "Access denied: no active hospital assignment is configured for your account."
        )

    if requested_hospital_id is not None:
        matched = next(
            (a for a in active_assignments if a.hospital_id == requested_hospital_id),
            None,
        )
        if matched is None or matched.hospital is None:
            raise LiaisonScopeForbiddenError(
                "Access denied: you do not hold an active assignment for the selected hospital."
            )
        return matched.hospital, active_assignments

    chosen = next((a for a in active_assignments if a.is_primary), None)
    if chosen is None and user.primary_hospital_id is not None:
        chosen = next(
            (a for a in active_assignments if a.hospital_id == user.primary_hospital_id),
            None,
        )
    if chosen is None:
        chosen = active_assignments[0]

    assert chosen.hospital is not None
    return chosen.hospital, active_assignments
