"""Appointment scheduling and patient transfer coordination SQLAlchemy models."""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    APPOINTMENT_STATUS_ENUM,
    TRANSFER_STATUS_ENUM,
    AppointmentStatus,
    TransferStatus,
)

if TYPE_CHECKING:
    from app.models.hospital import Hospital, HospitalDepartment
    from app.models.referral import Referral
    from app.models.user import User


class Appointment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Confirmed receiving hospital intake or specialist appointment."""

    __tablename__ = "appointments"

    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referrals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospital_departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    scheduled_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )
    scheduled_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    location_details: Mapped[str | None] = mapped_column(String(255), nullable=True)
    attending_clinician: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[AppointmentStatus] = mapped_column(
        APPOINTMENT_STATUS_ENUM,
        nullable=False,
        default=AppointmentStatus.SCHEDULED,
        index=True,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    referral: Mapped["Referral"] = relationship(back_populates="appointments")
    hospital: Mapped["Hospital"] = relationship()
    department: Mapped["HospitalDepartment | None"] = relationship()
    confirmed_by_user: Mapped["User | None"] = relationship()


class Transfer(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Inter-hospital patient transport, dispatch, arrival, and handover record."""

    __tablename__ = "transfers"

    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referrals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    from_hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    to_hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    coordinated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    handover_received_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    transport_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    escort_details: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[TransferStatus] = mapped_column(
        TRANSFER_STATUS_ENUM,
        nullable=False,
        default=TransferStatus.PLANNED,
        index=True,
    )
    departed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    handover_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    handover_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    referral: Mapped["Referral"] = relationship(back_populates="transfers")
    from_hospital: Mapped["Hospital"] = relationship(foreign_keys=[from_hospital_id])
    to_hospital: Mapped["Hospital"] = relationship(foreign_keys=[to_hospital_id])
    coordinated_by_user: Mapped["User | None"] = relationship(foreign_keys=[coordinated_by_user_id])
    handover_received_by_user: Mapped["User | None"] = relationship(
        foreign_keys=[handover_received_by_user_id]
    )
