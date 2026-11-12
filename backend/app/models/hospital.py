"""Hospital network, department, specialty, and resource SQLAlchemy models."""

from datetime import datetime
from typing import TYPE_CHECKING
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    DATA_ORIGIN_ENUM,
    RESOURCE_AVAILABILITY_ENUM,
    RESOURCE_TYPE_ENUM,
    VERIFICATION_STATUS_ENUM,
    DataOrigin,
    ResourceAvailabilityStatus,
    ResourceType,
    VerificationStatus,
)

if TYPE_CHECKING:
    from app.models.referral import Referral
    from app.models.user import HospitalLiaisonAssignment, User


class Hospital(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered hospital facility participating in the referral network."""

    __tablename__ = "hospitals"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    city: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False, default="Ethiopia")
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    facility_level: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    is_demo_seed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    data_origin: Mapped[DataOrigin] = mapped_column(
        DATA_ORIGIN_ENUM,
        nullable=False,
        default=DataOrigin.ADMIN_REGISTERED,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    departments: Mapped[list["HospitalDepartment"]] = relationship(
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    resources: Mapped[list["HospitalResource"]] = relationship(
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    liaison_assignments: Mapped[list["HospitalLiaisonAssignment"]] = relationship(
        back_populates="hospital",
        cascade="all, delete-orphan",
    )
    outgoing_referrals: Mapped[list["Referral"]] = relationship(
        back_populates="referring_hospital",
        foreign_keys="Referral.referring_hospital_id",
    )
    incoming_referrals: Mapped[list["Referral"]] = relationship(
        back_populates="current_receiving_hospital",
        foreign_keys="Referral.current_receiving_hospital_id",
    )


class Specialty(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical medical specialty taxonomy used across hospitals and referrals."""

    __tablename__ = "specialties"

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    departments: Mapped[list["HospitalDepartment"]] = relationship(back_populates="specialty")
    resources: Mapped[list["HospitalResource"]] = relationship(back_populates="specialty")


class HospitalDepartment(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Operational clinical department within a registered hospital."""

    __tablename__ = "hospital_departments"
    __table_args__ = (
        UniqueConstraint("hospital_id", "name", name="uq_hospital_departments_hospital_name"),
    )

    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("specialties.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    hospital: Mapped["Hospital"] = relationship(back_populates="departments")
    specialty: Mapped["Specialty | None"] = relationship(back_populates="departments")
    resources: Mapped[list["HospitalResource"]] = relationship(back_populates="department")


class HospitalResource(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Registered hospital capacity/equipment with explicit verification provenance."""

    __tablename__ = "hospital_resources"
    __table_args__ = (
        UniqueConstraint(
            "hospital_id",
            "resource_type",
            "name",
            name="uq_hospital_resources_hospital_type_name",
        ),
        CheckConstraint(
            "total_capacity IS NULL OR total_capacity >= 0",
            name="non_negative_total_capacity",
        ),
        CheckConstraint(
            "available_capacity IS NULL OR available_capacity >= 0",
            name="non_negative_available_capacity",
        ),
        CheckConstraint(
            "total_capacity IS NULL OR available_capacity IS NULL OR available_capacity <= total_capacity",
            name="available_lte_total_capacity",
        ),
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
    specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("specialties.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    resource_type: Mapped[ResourceType] = mapped_column(
        RESOURCE_TYPE_ENUM,
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    availability_status: Mapped[ResourceAvailabilityStatus] = mapped_column(
        RESOURCE_AVAILABILITY_ENUM,
        nullable=False,
        default=ResourceAvailabilityStatus.UNKNOWN,
        index=True,
    )
    verification_status: Mapped[VerificationStatus] = mapped_column(
        VERIFICATION_STATUS_ENUM,
        nullable=False,
        default=VerificationStatus.UNVERIFIED,
        index=True,
    )
    is_demo_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    hospital: Mapped["Hospital"] = relationship(back_populates="resources")
    department: Mapped["HospitalDepartment | None"] = relationship(back_populates="resources")
    specialty: Mapped["Specialty | None"] = relationship(back_populates="resources")
    verified_by_user: Mapped["User | None"] = relationship(
        back_populates="verified_resources",
        foreign_keys=[verified_by_user_id],
    )
