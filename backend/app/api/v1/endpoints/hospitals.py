"""Hospital-scoped read endpoints enforcing tenant isolation."""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, verify_hospital_access
from app.db.session import get_db
from app.models.enums import UserRole
from app.models.hospital import Hospital
from app.models.user import User
from app.schemas.auth import HospitalSummary
from app.services.user_service import get_accessible_hospital_ids

router = APIRouter(prefix="/hospitals", tags=["hospitals"])


@router.get("", response_model=list[HospitalSummary], summary="List hospitals within caller scope")
def list_scoped_hospitals(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[HospitalSummary]:
    """Return all hospitals for Super Admin, or only assigned hospitals for liaisons."""
    stmt = select(Hospital).order_by(Hospital.name.asc())
    if current_user.role != UserRole.SUPER_ADMIN:
        allowed_ids = get_accessible_hospital_ids(db, current_user)
        if not allowed_ids:
            return []
        stmt = stmt.where(Hospital.id.in_(allowed_ids))

    hospitals = db.scalars(stmt).all()
    return [HospitalSummary.model_validate(h) for h in hospitals]


@router.get("/{hospital_id}", response_model=HospitalSummary, summary="Retrieve hospital by ID")
def get_scoped_hospital(
    hospital_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HospitalSummary:
    """Return details for a hospital only if authorized for the current user."""
    hospital = verify_hospital_access(hospital_id, current_user, db)
    return HospitalSummary.model_validate(hospital)
