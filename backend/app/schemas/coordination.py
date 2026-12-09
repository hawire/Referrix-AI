"""Pydantic schemas for Phase 12 appointments, transfers, and workflow notifications."""

from datetime import datetime
import uuid

from pydantic import BaseModel, Field

from app.models.enums import AppointmentStatus, TransferStatus


class AppointmentCreateRequest(BaseModel):
    """Request to schedule or confirm a receiving hospital intake appointment."""

    department_id: uuid.UUID | None = None
    scheduled_start: datetime
    scheduled_end: datetime | None = None
    location_details: str | None = Field(default=None, max_length=255)
    attending_clinician: str | None = Field(default=None, max_length=255)
    confirm_immediately: bool = True
    notes: str | None = Field(default=None, max_length=1000)


class AppointmentUpdateRequest(BaseModel):
    """Request to update, reschedule, confirm, complete, or cancel an appointment."""

    department_id: uuid.UUID | None = None
    scheduled_start: datetime | None = None
    scheduled_end: datetime | None = None
    location_details: str | None = Field(default=None, max_length=255)
    attending_clinician: str | None = Field(default=None, max_length=255)
    status: AppointmentStatus | None = None
    notes: str | None = Field(default=None, max_length=1000)


class AppointmentResponse(BaseModel):
    """Serialized appointment coordination record."""

    id: uuid.UUID
    referral_id: uuid.UUID
    hospital_id: uuid.UUID
    hospital_name: str
    hospital_code: str
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    confirmed_by_user_id: uuid.UUID | None = None
    confirmed_by_name: str | None = None
    scheduled_start: datetime
    scheduled_end: datetime | None = None
    location_details: str | None = None
    attending_clinician: str | None = None
    status: AppointmentStatus
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class TransferCreateRequest(BaseModel):
    """Request to initiate physical patient transfer coordination for an accepted referral."""

    transport_mode: str = Field(min_length=2, max_length=64)
    escort_details: str | None = Field(default=None, max_length=255)
    handover_notes: str | None = Field(default=None, max_length=1000)


class TransferUpdateRequest(BaseModel):
    """Request to advance or update transfer status and handover timestamps."""

    status: TransferStatus
    transport_mode: str | None = Field(default=None, max_length=64)
    escort_details: str | None = Field(default=None, max_length=255)
    handover_notes: str | None = Field(default=None, max_length=1000)


class TransferResponse(BaseModel):
    """Serialized inter-hospital transfer and handover record."""

    id: uuid.UUID
    referral_id: uuid.UUID
    from_hospital_id: uuid.UUID
    from_hospital_code: str
    from_hospital_name: str
    to_hospital_id: uuid.UUID
    to_hospital_code: str
    to_hospital_name: str
    coordinated_by_user_id: uuid.UUID | None = None
    coordinated_by_name: str | None = None
    handover_received_by_user_id: uuid.UUID | None = None
    handover_received_by_name: str | None = None
    transport_mode: str | None = None
    escort_details: str | None = None
    status: TransferStatus
    departed_at: datetime | None = None
    arrived_at: datetime | None = None
    handover_completed_at: datetime | None = None
    handover_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class NotificationDeliveryChannelStatus(BaseModel):
    """Honest status report for external notification delivery adapters."""

    channel: str
    configured: bool
    delivered: bool
    status: str
    detail: str


class NotificationItemResponse(BaseModel):
    """Privacy-preserving in-app notification record (no clinical PHI details)."""

    id: uuid.UUID
    recipient_user_id: uuid.UUID | None = None
    hospital_id: uuid.UUID | None = None
    hospital_code: str | None = None
    referral_id: uuid.UUID | None = None
    notification_type: str
    title: str
    message: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    """Paginated scoped notifications and external channel configuration readiness."""

    items: list[NotificationItemResponse]
    total: int
    unread_count: int
    channels: list[NotificationDeliveryChannelStatus]
