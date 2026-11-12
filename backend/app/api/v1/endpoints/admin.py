"""Super Admin overview, liaison account management, and audit activity endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_super_admin
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.governance import AuditLog
from app.models.hospital import Hospital
from app.models.user import HospitalLiaisonAssignment, User
from app.schemas.admin import (
    AdminOverviewResponse,
    AuditLogEntryResponse,
    NetworkOverviewStats,
)
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse, UserProfileResponse
from app.schemas.user import (
    AssignHospitalRequest,
    CreateLiaisonAssignmentRequest,
    CreateLiaisonUserRequest,
    UpdateAccountStatusRequest,
    UpdateAssignmentStatusRequest,
)
from app.services.user_service import (
    AssignmentConflictError,
    AssignmentNotFoundError,
    DepartmentNotFoundError,
    HospitalNotFoundError,
    SelfDeactivationError,
    UserAlreadyExistsError,
    UserNotFoundError,
    assign_liaison_responsibility,
    assign_user_to_hospital,
    create_liaison_user,
    set_assignment_active_status,
    set_user_active_status,
)

router = APIRouter(prefix="/admin", tags=["super-admin"])


@router.get(
    "/overview",
    response_model=AdminOverviewResponse,
    summary="Super Admin network overview",
)
def get_admin_overview(
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> AdminOverviewResponse:
    """Return real database statistics, registered hospitals, and recent audit activity."""
    total_hospitals = db.scalar(select(func.count(Hospital.id))) or 0
    active_hospitals = (
        db.scalar(select(func.count(Hospital.id)).where(Hospital.is_active.is_(True))) or 0
    )
    demo_seed_hospitals = (
        db.scalar(select(func.count(Hospital.id)).where(Hospital.is_demo_seed.is_(True))) or 0
    )
    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    super_admins = (
        db.scalar(select(func.count(User.id)).where(User.role == UserRole.SUPER_ADMIN)) or 0
    )
    referring_liaisons = (
        db.scalar(select(func.count(User.id)).where(User.role == UserRole.REFERRING_LIAISON)) or 0
    )
    receiving_liaisons = (
        db.scalar(select(func.count(User.id)).where(User.role == UserRole.RECEIVING_LIAISON)) or 0
    )
    active_assignments = (
        db.scalar(
            select(func.count(HospitalLiaisonAssignment.id)).where(
                HospitalLiaisonAssignment.is_active.is_(True)
            )
        )
        or 0
    )
    total_audit_events = db.scalar(select(func.count(AuditLog.id))) or 0

    hospitals = db.scalars(select(Hospital).order_by(Hospital.name.asc())).all()
    recent_logs = db.scalars(
        select(AuditLog).order_by(AuditLog.created_at.desc()).limit(10)
    ).all()

    return AdminOverviewResponse(
        stats=NetworkOverviewStats(
            total_hospitals=total_hospitals,
            active_hospitals=active_hospitals,
            demo_seed_hospitals=demo_seed_hospitals,
            total_users=total_users,
            active_users=active_users,
            super_admins=super_admins,
            referring_liaisons=referring_liaisons,
            receiving_liaisons=receiving_liaisons,
            active_liaison_assignments=active_assignments,
            total_audit_events=total_audit_events,
        ),
        hospitals=[HospitalSummary.model_validate(h) for h in hospitals],
        recent_audit_logs=[AuditLogEntryResponse.model_validate(log) for log in recent_logs],
    )


@router.get("/users", response_model=list[UserProfileResponse], summary="List platform users")
def list_users(
    role: UserRole | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    hospital_id: uuid.UUID | None = Query(default=None),
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[UserProfileResponse]:
    """List users with optional role, active-status, and hospital filters."""
    stmt = (
        select(User)
        .options(
            selectinload(User.primary_hospital),
            selectinload(User.liaison_assignments).selectinload(HospitalLiaisonAssignment.hospital),
        )
        .order_by(User.created_at.desc())
    )
    if role is not None:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    if hospital_id is not None:
        stmt = stmt.where(User.primary_hospital_id == hospital_id)

    users = db.scalars(stmt).all()
    return [UserProfileResponse.model_validate(u) for u in users]


@router.post(
    "/users",
    response_model=UserProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a hospital liaison account",
)
def create_user(
    payload: CreateLiaisonUserRequest,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Create a Referring or Receiving Liaison user account (Super Admin only)."""
    try:
        user = create_liaison_user(db, actor=actor, payload=payload)
    except UserAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except HospitalNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UserProfileResponse.model_validate(user)


@router.patch(
    "/users/{user_id}/hospital",
    response_model=UserProfileResponse,
    summary="Assign a user to a hospital",
)
def update_user_hospital(
    user_id: uuid.UUID,
    payload: AssignHospitalRequest,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Assign or clear a user's primary hospital."""
    try:
        user = assign_user_to_hospital(
            db, actor=actor, user_id=user_id, hospital_id=payload.hospital_id
        )
    except (UserNotFoundError, HospitalNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UserProfileResponse.model_validate(user)


@router.patch(
    "/users/{user_id}/status",
    response_model=UserProfileResponse,
    summary="Activate or deactivate a user account",
)
def update_user_status(
    user_id: uuid.UUID,
    payload: UpdateAccountStatusRequest,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    """Enable or disable a user account."""
    try:
        user = set_user_active_status(
            db, actor=actor, user_id=user_id, is_active=payload.is_active
        )
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except SelfDeactivationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return UserProfileResponse.model_validate(user)


@router.post(
    "/users/{user_id}/assignments",
    response_model=LiaisonAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign liaison responsibility at a hospital",
)
def create_liaison_assignment(
    user_id: uuid.UUID,
    payload: CreateLiaisonAssignmentRequest,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> LiaisonAssignmentResponse:
    """Create a hospital liaison responsibility record for a liaison user."""
    try:
        assignment = assign_liaison_responsibility(
            db, actor=actor, user_id=user_id, payload=payload
        )
    except (UserNotFoundError, HospitalNotFoundError, DepartmentNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AssignmentConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return LiaisonAssignmentResponse.model_validate(assignment)


@router.patch(
    "/assignments/{assignment_id}/status",
    response_model=LiaisonAssignmentResponse,
    summary="Activate or deactivate a liaison assignment",
)
def update_assignment_status(
    assignment_id: uuid.UUID,
    payload: UpdateAssignmentStatusRequest,
    actor: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> LiaisonAssignmentResponse:
    """Enable or disable a specific hospital liaison assignment."""
    try:
        assignment = set_assignment_active_status(
            db, actor=actor, assignment_id=assignment_id, is_active=payload.is_active
        )
    except AssignmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return LiaisonAssignmentResponse.model_validate(assignment)


@router.get(
    "/audit-logs",
    response_model=list[AuditLogEntryResponse],
    summary="List recent system audit activity",
)
def list_audit_logs(
    limit: int = Query(default=25, ge=1, le=100),
    _: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
) -> list[AuditLogEntryResponse]:
    """Return recent persisted audit log events."""
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return [AuditLogEntryResponse.model_validate(entry) for entry in logs]
