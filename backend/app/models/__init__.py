"""Normalized SQLAlchemy ORM models registered with Base.metadata."""

from app.db.base import Base
from app.models.conversation import Conversation, ConversationMessage, ReferralDraft
from app.models.coordination import Appointment, Transfer
from app.models.enums import (
    AppointmentStatus,
    ConversationStatus,
    DataOrigin,
    DestinationAttemptStatus,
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
    "ConversationMessage",
    "ConversationStatus",
    "DataOrigin",
    "DestinationAttemptStatus",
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
