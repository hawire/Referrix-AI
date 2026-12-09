"""Authenticated notification feed and mark-as-read endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.coordination import NotificationItemResponse, NotificationListResponse
from app.services.notification_service import (
    NotificationAccessDeniedError,
    NotificationNotFoundError,
    list_user_notifications,
    mark_all_notifications_read,
    mark_notification_read,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=NotificationListResponse,
    summary="List hospital-scoped workflow notifications and delivery channel status",
)
def list_notifications_endpoint(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    """Return scoped in-app workflow alerts without exposing clinical PHI details."""
    return list_user_notifications(
        db,
        user=current_user,
        unread_only=unread_only,
        limit=limit,
        offset=offset,
        settings=get_settings(),
    )


@router.patch(
    "/{notification_id}/read",
    response_model=NotificationItemResponse,
    summary="Mark a notification inside caller scope as read",
)
def mark_notification_read_endpoint(
    notification_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationItemResponse:
    """Mark notification read cleanly within recipient/hospital scope."""
    try:
        return mark_notification_read(db, user=current_user, notification_id=notification_id)
    except NotificationNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except NotificationAccessDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post(
    "/read-all",
    summary="Mark all scoped unread notifications as read",
)
def mark_all_read_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Mark every unread scoped notification read and return updated count."""
    updated = mark_all_notifications_read(db, user=current_user)
    return {"updated_count": updated}
