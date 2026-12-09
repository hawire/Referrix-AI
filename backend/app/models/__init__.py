"""Normalized SQLAlchemy ORM models registered with Base.metadata."""

from app.db.base import Base
from app.models.conversation import (
    Conversation,
    ConversationMemory,
    ConversationMessage,
    ReferralDraft,
)
from app.models.coordination import Appointment, Transfer
from app.models.enums import (
    AppointmentStatus,
    ConversationStatus,
    DataOrigin,
    DestinationAttemptStatus,
    DraftExtractionStatus,
    LiaisonRole,
    MessageRole,
    ReferralDecision,
    ReferralStatus,
    ResourceAvailabilityStatus,
    ResourceType,
    TransferStatus,
    UrgencyLevel,
    UserRole,
    VerificationStatus,
)
from app.models.governance import AuditLog, Notification
from app.models.hospital import Hospital, HospitalDepartment, HospitalResource, Specialty
from app.models.referral import (
    Referral,
    ReferralDestinationAttempt,
    ReferralDocument,
    ReferralResponse,
)
from app.models.user import HospitalLiaisonAssignment, User

__all__ = [
    "Base",
    "Appointment",
    "AppointmentStatus",
    "AuditLog",
    "Conversation",
    "ConversationMemory",
    "ConversationMessage",
    "ConversationStatus",
    "DataOrigin",
    "DestinationAttemptStatus",
    "DraftExtractionStatus",
    "Hospital",
    "HospitalDepartment",
    "HospitalLiaisonAssignment",
    "HospitalResource",
    "LiaisonRole",
    "MessageRole",
    "Notification",
    "Referral",
    "ReferralDecision",
    "ReferralDestinationAttempt",
    "ReferralDocument",
    "ReferralDraft",
    "ReferralResponse",
    "ReferralStatus",
    "ResourceAvailabilityStatus",
    "ResourceType",
    "Specialty",
    "Transfer",
    "TransferStatus",
    "UrgencyLevel",
    "User",
    "UserRole",
    "VerificationStatus",
]
