"""Shared role-matched active hospital scope authorization helpers for liaison services."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import LiaisonRole, UserRole
from app.models.hospital import Hospital
from app.models.user import HospitalLiaisonAssignment, User


class LiaisonScopeForbiddenError(Exception):
    """Raised when a liaison lacks an active role-matching assignment for the target hospital."""


def expected_liaison_role_for_user(user: User) -> LiaisonRole:
    """Map an authenticated liaison user account role to its required assignment capacity."""
    if user.role == UserRole.REFERRING_LIAISON:
        return LiaisonRole.REFERRING
    if user.role == UserRole.RECEIVING_LIAISON:
        return LiaisonRole.RECEIVING
    raise LiaisonScopeForbiddenError("Only authorized hospital liaisons may access this workspace.")


def list_active_role_assignments(
    session: Session,
    *,
    user: User,
    required_role: LiaisonRole,
) -> list[HospitalLiaisonAssignment]:
    """Return active liaison assignments matching required_role and attached to active hospitals."""
    stmt = (
        select(HospitalLiaisonAssignment)
        .join(Hospital, Hospital.id == HospitalLiaisonAssignment.hospital_id)
        .options(
            selectinload(HospitalLiaisonAssignment.hospital),
            selectinload(HospitalLiaisonAssignment.department),
        )
        .where(
            HospitalLiaisonAssignment.user_id == user.id,
            HospitalLiaisonAssignment.liaison_role == required_role,
            HospitalLiaisonAssignment.is_active.is_(True),
            Hospital.is_active.is_(True),
        )
        .order_by(
            HospitalLiaisonAssignment.is_primary.desc(),
            Hospital.name.asc(),
        )
    )
    return list(session.scalars(stmt).all())


def resolve_authorized_hospital_scope(
    session: Session,
    *,
    user: User,
    required_role: LiaisonRole,
    requested_hospital_id: uuid.UUID | None,
) -> tuple[Hospital, list[HospitalLiaisonAssignment]]:
    """Enforce active role-matched hospital assignment isolation and select target hospital."""
    active_assignments = list_active_role_assignments(
        session,
        user=user,
        required_role=required_role,
    )
    if not active_assignments:
        role_label = "referring" if required_role == LiaisonRole.REFERRING else "receiving"
        raise LiaisonScopeForbiddenError(
            f"Access denied: no active {role_label} hospital assignment is configured for your account."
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

    assert chosen.hospital is None or True
    assert chosen.hospital is not None
    return chosen.hospital, active_assignments
