"""Canonical referrals, destination routing history, documents, and responses."""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    DESTINATION_ATTEMPT_STATUS_ENUM,
    REFERRAL_DECISION_ENUM,
    REFERRAL_STATUS_ENUM,
    URGENCY_LEVEL_ENUM,
    DestinationAttemptStatus,
    ReferralDecision,
    ReferralStatus,
    UrgencyLevel,
)

if TYPE_CHECKING:
    from app.models.conversation import Conversation, ReferralDraft
    from app.models.coordination import Appointment, Transfer
    from app.models.governance import Notification
    from app.models.hospital import Hospital, Specialty
    from app.models.user import User


class Referral(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Canonical patient referral record preserving ID and audit history across re-routing."""

    __tablename__ = "referrals"

    referral_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    draft_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referral_drafts.id", ondelete="SET NULL"),
        unique=True,
        nullable=True,
        index=True,
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    referring_hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    current_receiving_hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    required_specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("specialties.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[ReferralStatus] = mapped_column(
        REFERRAL_STATUS_ENUM,
        nullable=False,
        default=ReferralStatus.REFERRAL_DRAFT,
        index=True,
    )
    urgency_level: Mapped[UrgencyLevel] = mapped_column(
        URGENCY_LEVEL_ENUM,
        nullable=False,
        default=UrgencyLevel.URGENT,
        index=True,
    )
    patient_synthetic_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    clinical_summary: Mapped[str] = mapped_column(Text, nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)

    draft: Mapped["ReferralDraft | None"] = relationship(back_populates="referral")
    conversation: Mapped["Conversation | None"] = relationship()
    referring_hospital: Mapped["Hospital"] = relationship(
        back_populates="outgoing_referrals",
        foreign_keys=[referring_hospital_id],
    )
    current_receiving_hospital: Mapped["Hospital | None"] = relationship(
        back_populates="incoming_referrals",
        foreign_keys=[current_receiving_hospital_id],
    )
    created_by_user: Mapped["User"] = relationship()
    required_specialty: Mapped["Specialty | None"] = relationship()
    destination_attempts: Mapped[list["ReferralDestinationAttempt"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
        order_by="ReferralDestinationAttempt.attempt_number",
    )
    documents: Mapped[list["ReferralDocument"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
        order_by="ReferralDocument.version",
    )
    responses: Mapped[list["ReferralResponse"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
        order_by="ReferralResponse.responded_at",
    )
    appointments: Mapped[list["Appointment"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
    )
    transfers: Mapped[list["Transfer"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
    )
    notifications: Mapped[list["Notification"]] = relationship(
        back_populates="referral",
        cascade="all, delete-orphan",
    )


class ReferralDestinationAttempt(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Tracks each receiving hospital coordination attempt for a canonical referral."""

    __tablename__ = "referral_destination_attempts"
    __table_args__ = (
        UniqueConstraint(
            "referral_id",
            "attempt_number",
            name="uq_referral_destination_attempts_ref_num",
        ),
        CheckConstraint("attempt_number >= 1", name="positive_attempt_number"),
        Index(
            "uq_active_destination_attempt_per_referral",
            "referral_id",
            unique=True,
            postgresql_where=text("is_active_attempt IS TRUE"),
        ),
    )

    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referrals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    receiving_hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[DestinationAttemptStatus] = mapped_column(
        DESTINATION_ATTEMPT_STATUS_ENUM,
        nullable=False,
        default=DestinationAttemptStatus.PROPOSED,
        index=True,
    )
    initiated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    match_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    match_rationale: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    change_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active_attempt: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    referral: Mapped["Referral"] = relationship(back_populates="destination_attempts")
    receiving_hospital: Mapped["Hospital"] = relationship()
    initiated_by_user: Mapped["User | None"] = relationship()
    responses: Mapped[list["ReferralResponse"]] = relationship(back_populates="destination_attempt")


class ReferralDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned generated referral document packet and secure storage metadata."""

    __tablename__ = "referral_documents"
    __table_args__ = (
        CheckConstraint(
            "referral_id IS NOT NULL OR draft_id IS NOT NULL",
            name="document_parent_required",
        ),
        CheckConstraint("version >= 1", name="positive_document_version"),
    )

    referral_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referrals.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    draft_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referral_drafts.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    document_type: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="CLINICAL_REFERRAL_PACKET",
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content_format: Mapped[str] = mapped_column(String(32), nullable=False, default="JSON_HTML")
    structured_content: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    storage_relative_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_draft_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)

    referral: Mapped["Referral | None"] = relationship(back_populates="documents")
    draft: Mapped["ReferralDraft | None"] = relationship(back_populates="documents")
    generated_by_user: Mapped["User | None"] = relationship()


class ReferralResponse(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Receiving hospital review decisions, info requests, and clinical rationales."""

    __tablename__ = "referral_responses"

    referral_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referrals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    destination_attempt_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("referral_destination_attempts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    responder_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    decision: Mapped[ReferralDecision] = mapped_column(
        REFERRAL_DECISION_ENUM,
        nullable=False,
        index=True,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_information: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    verified_resources_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    responded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )

    referral: Mapped["Referral"] = relationship(back_populates="responses")
    destination_attempt: Mapped["ReferralDestinationAttempt | None"] = relationship(
        back_populates="responses"
    )
    hospital: Mapped["Hospital"] = relationship()
    responder_user: Mapped["User"] = relationship()
