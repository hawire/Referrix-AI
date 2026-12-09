"""Hospital-scoped Referring and Receiving Liaison dashboard API endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_receiving_liaison, require_referring_liaison
from app.db.session import get_db
from app.models.user import User
from app.schemas.liaison_dashboard import (
    ReceivingDashboardResponse,
    ReferringDashboardResponse,
)
from app.services.liaison_dashboard_service import (
    LiaisonScopeForbiddenError,
    get_receiving_dashboard,
    get_referring_dashboard,
)

router = APIRouter(prefix="/liaison/dashboard", tags=["liaison-dashboards"])


@router.get(
    "/referring",
    response_model=ReferringDashboardResponse,
    summary="Retrieve Referring Liaison hospital dashboard",
)
def read_referring_dashboard(
    hospital_id: uuid.UUID | None = Query(default=None),
    recent_limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(require_referring_liaison),
    db: Session = Depends(get_db),
) -> ReferringDashboardResponse:
    """Return referring statistics and activity strictly for an authorized hospital."""
    try:
        return get_referring_dashboard(
            db,
            user=current_user,
            requested_hospital_id=hospital_id,
            recent_limit=recent_limit,
        )
    except LiaisonScopeForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get(
    "/receiving",
    response_model=ReceivingDashboardResponse,
    summary="Retrieve Receiving Liaison hospital dashboard",
)
def read_receiving_dashboard(
    hospital_id: uuid.UUID | None = Query(default=None),
    recent_limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(require_receiving_liaison),
    db: Session = Depends(get_db),
) -> ReceivingDashboardResponse:
    """Return incoming referral statistics and activity strictly for an authorized hospital."""
    try:
        return get_receiving_dashboard(
            db,
            user=current_user,
            requested_hospital_id=hospital_id,
            recent_limit=recent_limit,
        )
    except LiaisonScopeForbiddenError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
