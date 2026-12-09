"""AI referral conversations, persisted messages, and patient-scoped referral drafts."""

from datetime import datetime
from typing import TYPE_CHECKING, Any
import uuid

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import (
    CONVERSATION_STATUS_ENUM,
    DRAFT_EXTRACTION_STATUS_ENUM,
    MESSAGE_ROLE_ENUM,
    URGENCY_LEVEL_ENUM,
    ConversationStatus,
    DraftExtractionStatus,
    MessageRole,
    UrgencyLevel,
)

if TYPE_CHECKING:
    from app.models.hospital import Hospital, Specialty
    from app.models.referral import Referral, ReferralDocument
    from app.models.user import User


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Patient-specific AI referral coordination conversation owned by a liaison."""

    __tablename__ = "conversations"

    hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    liaison_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        default="New Patient Referral Conversation",
    )
    status: Mapped[ConversationStatus] = mapped_column(
        CONVERSATION_STATUS_ENUM,
        nullable=False,
        default=ConversationStatus.ACTIVE,
        index=True,
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    hospital: Mapped["Hospital"] = relationship()
    liaison_user: Mapped["User"] = relationship(
        back_populates="conversations",
        foreign_keys=[liaison_user_id],
    )
    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.sequence_number",
    )
    memory: Mapped["ConversationMemory | None"] = relationship(
        back_populates="conversation",
        uselist=False,
        cascade="all, delete-orphan",
    )
    referral_draft: Mapped["ReferralDraft | None"] = relationship(
        back_populates="conversation",
        uselist=False,
        cascade="all, delete-orphan",
    )


class ConversationMessage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Ordered message turn persisted within an AI referral conversation."""

    __tablename__ = "conversation_messages"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence_number",
            name="uq_conversation_messages_conv_seq",
        ),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    role: Mapped[MessageRole] = mapped_column(MESSAGE_ROLE_ENUM, nullable=False)
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    structured_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    tool_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tool_call_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    token_usage: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")
    sender_user: Mapped["User | None"] = relationship()


class ConversationMemory(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Persisted rolling conversation memory summary and context watermark."""

    __tablename__ = "conversation_memories"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    summary_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    summarized_until_sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summarized_message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    memory_token_estimate: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_name: Mapped[str | None] = mapped_column(String(100), nullable=True)

    conversation: Mapped["Conversation"] = relationship(back_populates="memory")


class ReferralDraft(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured clinical referral state extracted and validated for a conversation."""

    __tablename__ = "referral_drafts"

    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=True,
        index=True,
    )
    referring_hospital_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_synthetic_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)
    patient_age_group_or_age: Mapped[str | None] = mapped_column(String(64), nullable=True)
    patient_sex: Mapped[str | None] = mapped_column(String(32), nullable=True)
    chief_complaint: Mapped[str | None] = mapped_column(Text, nullable=True)
    clinical_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    working_diagnosis: Mapped[str | None] = mapped_column(Text, nullable=True)
    vitals_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    urgency_level: Mapped[UrgencyLevel | None] = mapped_column(URGENCY_LEVEL_ENUM, nullable=True)
    required_specialty_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("specialties.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    destination_hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("hospitals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    required_resources: Mapped[list[Any] | None] = mapped_column(JSONB, nullable=True)
    extraction_status: Mapped[DraftExtractionStatus] = mapped_column(
        DRAFT_EXTRACTION_STATUS_ENUM,
        nullable=False,
        default=DraftExtractionStatus.PENDING,
        server_default=DraftExtractionStatus.PENDING.value,
        index=True,
    )
    extracted_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    original_extracted_data: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    missing_fields: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    conflicting_fields: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    validation_errors: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    last_extracted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_extracted_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    draft_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    is_validated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    liaison_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    conversation: Mapped["Conversation | None"] = relationship(back_populates="referral_draft")
    referring_hospital: Mapped["Hospital"] = relationship(foreign_keys=[referring_hospital_id])
    destination_hospital: Mapped["Hospital | None"] = relationship(
        foreign_keys=[destination_hospital_id]
    )
    created_by_user: Mapped["User"] = relationship()
    required_specialty: Mapped["Specialty | None"] = relationship()
    referral: Mapped["Referral | None"] = relationship(back_populates="draft", uselist=False)
    documents: Mapped[list["ReferralDocument"]] = relationship(back_populates="draft")
