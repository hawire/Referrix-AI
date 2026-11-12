"""User accounts and hospital liaison assignment SQLAlchemy models."""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import LIAISON_ROLE_ENUM, USER_ROLE_ENUM, LiaisonRole, UserRole

if TYPE_CHECKING:
    from app.models.conversation import Conversation
    from app.models.governance import AuditLog, Notification
    from app.models.hospital import Hospital, HospitalDepartment, HospitalResource


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authenticated platform account (Super Admin or Hospital Liaison)."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(USER_ROLE_ENUM, nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    primary_hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    is_demo_seed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    primary_hospital: Mapped["Hospital | None"] = relationship(foreign_keys=[primary_hospital_id])
    liaison_assignments: Mapped[list["HospitalLiaisonAssignment"]] = relationship(
        back_populates="user",
        foreign_keys="HospitalLiaisonAssignment.user_id",
        cascade="all, delete-orphan",
    )
    verified_resources: Mapped[list["HospitalResource"]] = relationship(
        back_populates="verified_by_user",
        foreign_keys="HospitalResource.verified_by_user_id",
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="liaison_user",
        foreign_keys="Conversation.liaison_user_id",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="recipient_user",
        foreign_keys="Notification.recipient_user_id",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        back_populates="actor_user",
        foreign_keys="AuditLog.actor_user_id",
    )


class HospitalLiaisonAssignment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit hospital-scoped assignment binding a user to a referring/receiving role."""

    __tablename__ = "hospital_liaison_assignments"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "hospital_id",
            "liaison_role",
            name="uq_liaison_assignment_user_hospital_role",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospital_departments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    liaison_role: Mapped[LiaisonRole] = mapped_column(
        LIAISON_ROLE_ENUM,
        nullable=False,
        index=True,
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped["User"] = relationship(
        back_populates="liaison_assignments",
        foreign_keys=[user_id],
    )
    hospital: Mapped["Hospital"] = relationship(back_populates="liaison_assignments")
    department: Mapped["HospitalDepartment | None"] = relationship()
    assigned_by_user: Mapped["User | None"] = relationship(foreign_keys=[assigned_by_user_id])
