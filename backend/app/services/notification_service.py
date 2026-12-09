"""Phase 12 notification persistence and configurable external delivery provider interfaces."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
import logging
import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, get_settings
from app.models.enums import LiaisonRole, UserRole
from app.models.governance import Notification
from app.models.user import User
from app.schemas.coordination import (
    NotificationDeliveryChannelStatus,
    NotificationItemResponse,
    NotificationListResponse,
)
from app.services.hospital_scope_service import list_active_role_assignments

logger = logging.getLogger(__name__)


class NotificationNotFoundError(Exception):
    """Raised when a notification does not exist."""


class NotificationAccessDeniedError(Exception):
    """Raised when a caller attempts to read or mark another hospital/user's notification."""


class ExternalNotificationProvider(ABC):
    """Abstract interface for optional external Email/SMS notification delivery adapters."""

    channel_name: str

    @abstractmethod
    def readiness_status(self, settings: Settings) -> NotificationDeliveryChannelStatus:
        """Report honest configuration readiness without exposing credentials."""

    @abstractmethod
    def dispatch(
        self,
        *,
        settings: Settings,
        notification_type: str,
        title: str,
        preview_message: str,
    ) -> NotificationDeliveryChannelStatus:
        """Attempt delivery only when explicitly enabled & configured; never claim fake sends."""


class EthioTelecomSMSProvider(ExternalNotificationProvider):
    """Configurable interface for future Ethio Telecom SMS gateway integration."""

    channel_name = "ethio_telecom_sms"

    def readiness_status(self, settings: Settings) -> NotificationDeliveryChannelStatus:
        configured = bool(
            settings.ETHIO_TELECOM_SMS_ENABLED
            and (settings.ETHIO_TELECOM_SMS_API_URL or "").strip().startswith("https://")
            and (settings.ETHIO_TELECOM_SMS_API_KEY or "").strip()
        )
        if not settings.ETHIO_TELECOM_SMS_ENABLED:
            return NotificationDeliveryChannelStatus(
                channel=self.channel_name,
                configured=False,
                delivered=False,
                status="disabled",
                detail="Ethio Telecom SMS gateway is disabled (ETHIO_TELECOM_SMS_ENABLED=false).",
            )
        if not configured:
            return NotificationDeliveryChannelStatus(
                channel=self.channel_name,
                configured=False,
                delivered=False,
                status="not_configured",
                detail="ETHIO_TELECOM_SMS_API_URL (https://) and ETHIO_TELECOM_SMS_API_KEY must be set in backend env.",
            )
        return NotificationDeliveryChannelStatus(
            channel=self.channel_name,
            configured=True,
            delivered=False,
            status="configured",
            detail="Ethio Telecom SMS interface configured (sender ID ready).",
        )

    def dispatch(
        self,
        *,
        settings: Settings,
        notification_type: str,
        title: str,
        preview_message: str,
    ) -> NotificationDeliveryChannelStatus:
        status_info = self.readiness_status(settings)
        if not status_info.configured:
            return status_info
        # Live Ethio Telecom gateway calls require institutional credentials and endpoint contract.
        logger.info(
            "Ethio Telecom SMS dispatch hook invoked for event=%s sender=%s",
            notification_type,
            settings.ETHIO_TELECOM_SMS_SENDER_ID,
        )
        return NotificationDeliveryChannelStatus(
            channel=self.channel_name,
            configured=True,
            delivered=False,
            status="queued_adapter_stub",
            detail="Gateway credentials configured; live SMS transmission requires carrier sandbox/production approval.",
        )


class EmailNotificationProvider(ExternalNotificationProvider):
    """Configurable interface for SMTP / institutional email notifications."""

    channel_name = "email_smtp"

    def readiness_status(self, settings: Settings) -> NotificationDeliveryChannelStatus:
        configured = bool(
            settings.EMAIL_NOTIFICATIONS_ENABLED
            and (settings.SMTP_HOST or "").strip()
            and (settings.SMTP_FROM_EMAIL or "").strip()
        )
        if not settings.EMAIL_NOTIFICATIONS_ENABLED:
            return NotificationDeliveryChannelStatus(
                channel=self.channel_name,
                configured=False,
                delivered=False,
                status="disabled",
                detail="Email notification dispatch is disabled (EMAIL_NOTIFICATIONS_ENABLED=false).",
            )
        if not configured:
            return NotificationDeliveryChannelStatus(
                channel=self.channel_name,
                configured=False,
                delivered=False,
                status="not_configured",
                detail="SMTP_HOST and SMTP_FROM_EMAIL must be configured in backend env.",
            )
        return NotificationDeliveryChannelStatus(
            channel=self.channel_name,
            configured=True,
            delivered=False,
            status="configured",
            detail="Email SMTP notification interface configured.",
        )

    def dispatch(
        self,
        *,
        settings: Settings,
        notification_type: str,
        title: str,
        preview_message: str,
    ) -> NotificationDeliveryChannelStatus:
        return self.readiness_status(settings)


_ETHIO_TELECOM_PROVIDER = EthioTelecomSMSProvider()
_EMAIL_PROVIDER = EmailNotificationProvider()


def get_notification_channel_statuses(
    settings: Settings | None = None,
) -> list[NotificationDeliveryChannelStatus]:
    """Return non-secret delivery channel readiness metadata."""
    cfg = settings or get_settings()
    return [
        NotificationDeliveryChannelStatus(
            channel="in_app",
            configured=True,
            delivered=True,
            status="active",
            detail="PostgreSQL-backed hospital-scoped in-app notifications active.",
        ),
        _ETHIO_TELECOM_PROVIDER.readiness_status(cfg),
        _EMAIL_PROVIDER.readiness_status(cfg),
    ]


def create_workflow_notification(
    session: Session,
    *,
    notification_type: str,
    title: str,
    message: str,
    hospital_id: uuid.UUID | None = None,
    recipient_user_id: uuid.UUID | None = None,
    referral_id: uuid.UUID | None = None,
    settings: Settings | None = None,
) -> Notification:
    """Persist an in-app notification without PHI and invoke external channel interfaces cleanly."""
    cfg = settings or get_settings()
    row = Notification(
        recipient_user_id=recipient_user_id,
        hospital_id=hospital_id,
        referral_id=referral_id,
        notification_type=notification_type,
        title=title[:255],
        message=message,
        is_read=False,
    )
    session.add(row)
    _ETHIO_TELECOM_PROVIDER.dispatch(
        settings=cfg,
        notification_type=notification_type,
        title=title,
        preview_message=message,
    )
    _EMAIL_PROVIDER.dispatch(
        settings=cfg,
        notification_type=notification_type,
        title=title,
        preview_message=message,
    )
    return row


def _user_hospital_scope_ids(session: Session, user: User) -> set[uuid.UUID]:
    if user.role == UserRole.REFERRING_LIAISON:
        return {
            a.hospital_id
            for a in list_active_role_assignments(session, user=user, required_role=LiaisonRole.REFERRING)
        }
    if user.role == UserRole.RECEIVING_LIAISON:
        return {
            a.hospital_id
            for a in list_active_role_assignments(session, user=user, required_role=LiaisonRole.RECEIVING)
        }
    return set()


def _serialize_notification(row: Notification) -> NotificationItemResponse:
    return NotificationItemResponse(
        id=row.id,
        recipient_user_id=row.recipient_user_id,
        hospital_id=row.hospital_id,
        hospital_code=row.hospital.code if row.hospital else None,
        referral_id=row.referral_id,
        notification_type=row.notification_type,
        title=row.title,
        message=row.message,
        is_read=row.is_read,
        read_at=row.read_at,
        created_at=row.created_at,
    )


def list_user_notifications(
    session: Session,
    *,
    user: User,
    unread_only: bool = False,
    limit: int = 30,
    offset: int = 0,
    settings: Settings | None = None,
) -> NotificationListResponse:
    """List scoped in-app notifications visible only to the caller and their active hospitals."""
    allowed_hospitals = _user_hospital_scope_ids(session, user)
    if allowed_hospitals:
        scope_filter = or_(
            Notification.recipient_user_id == user.id,
            Notification.hospital_id.in_(allowed_hospitals),
        )
    else:
        scope_filter = Notification.recipient_user_id == user.id

    conditions = [scope_filter]
    if unread_only:
        conditions.append(Notification.is_read.is_(False))

    total = int(session.scalar(select(func.count(Notification.id)).where(*conditions)) or 0)
    unread_count = int(
        session.scalar(
            select(func.count(Notification.id)).where(
                scope_filter,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    rows = list(
        session.scalars(
            select(Notification)
            .options(selectinload(Notification.hospital))
            .where(*conditions)
            .order_by(Notification.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return NotificationListResponse(
        items=[_serialize_notification(row) for row in rows],
        total=total,
        unread_count=unread_count,
        channels=get_notification_channel_statuses(settings),
    )


def mark_notification_read(
    session: Session,
    *,
    user: User,
    notification_id: uuid.UUID,
) -> NotificationItemResponse:
    """Mark a single notification as read after strict user/hospital authorization check."""
    row = session.scalar(
        select(Notification)
        .options(selectinload(Notification.hospital))
        .where(Notification.id == notification_id)
    )
    if row is None:
        raise NotificationNotFoundError("Notification not found.")

    allowed_hospitals = _user_hospital_scope_ids(session, user)
    authorized = (row.recipient_user_id == user.id) or (
        row.hospital_id is not None and row.hospital_id in allowed_hospitals
    )
    if not authorized:
        raise NotificationAccessDeniedError("Access denied: notification outside your hospital scope.")

    if not row.is_read:
        row.is_read = True
        row.read_at = datetime.now(timezone.utc)
        session.commit()
        session.refresh(row)

    return _serialize_notification(row)


def mark_all_notifications_read(session: Session, *, user: User) -> int:
    """Mark all unread scoped notifications as read for the calling user."""
    allowed_hospitals = _user_hospital_scope_ids(session, user)
    scope_filter = (
        or_(
            Notification.recipient_user_id == user.id,
            Notification.hospital_id.in_(allowed_hospitals),
        )
        if allowed_hospitals
        else (Notification.recipient_user_id == user.id)
    )
    now = datetime.now(timezone.utc)
    result = session.execute(
        update(Notification)
        .where(scope_filter, Notification.is_read.is_(False))
        .values(is_read=True, read_at=now)
    )
    session.commit()
    return int(result.rowcount or 0)
