"""Domain enumerations shared across SQLAlchemy models and PostgreSQL enum types."""

import enum
from sqlalchemy import Enum as SAEnum


class DataOrigin(str, enum.Enum):
    """Provenance distinguishing seeded demo entries from verified operational data."""

    DEMO_SEED = "DEMO_SEED"
    ADMIN_REGISTERED = "ADMIN_REGISTERED"
    VERIFIED_OPERATIONAL = "VERIFIED_OPERATIONAL"


class UserRole(str, enum.Enum):
    """System-wide authorization roles."""

    SUPER_ADMIN = "SUPER_ADMIN"
    REFERRING_LIAISON = "REFERRING_LIAISON"
    RECEIVING_LIAISON = "RECEIVING_LIAISON"


class LiaisonRole(str, enum.Enum):
    """Hospital liaison assignment capacities."""

    REFERRING = "REFERRING"
    RECEIVING = "RECEIVING"


class ResourceType(str, enum.Enum):
    """Categorized hospital resource types."""

    BED = "BED"
    ICU_BED = "ICU_BED"
    NICU_BED = "NICU_BED"
    EQUIPMENT = "EQUIPMENT"
    DIAGNOSTIC = "DIAGNOSTIC"
    SERVICE = "SERVICE"
    BLOOD_BANK = "BLOOD_BANK"
    OPERATING_THEATER = "OPERATING_THEATER"
    OTHER = "OTHER"


class ResourceAvailabilityStatus(str, enum.Enum):
    """Operational availability status of a hospital resource."""

    UNKNOWN = "UNKNOWN"
    AVAILABLE = "AVAILABLE"
    LIMITED = "LIMITED"
    UNAVAILABLE = "UNAVAILABLE"
    MAINTENANCE = "MAINTENANCE"


class VerificationStatus(str, enum.Enum):
    """Verification state preventing unverified or demo data from being treated as live."""

    UNVERIFIED = "UNVERIFIED"
    DEMO_ONLY = "DEMO_ONLY"
    VERIFIED = "VERIFIED"
    STALE = "STALE"


class DraftExtractionStatus(str, enum.Enum):
    """Lifecycle state of structured AI extraction and human verification on a referral draft."""

    PENDING = "PENDING"
    EXTRACTED = "EXTRACTED"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    HAS_CONFLICTS = "HAS_CONFLICTS"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"


class ConversationStatus(str, enum.Enum):
    """State of an AI referral conversation thread."""

    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    COMPLETED = "COMPLETED"


class MessageRole(str, enum.Enum):
    """Participant role in a persisted conversation transcript."""

    SYSTEM = "SYSTEM"
    USER = "USER"
    ASSISTANT = "ASSISTANT"
    TOOL = "TOOL"


class UrgencyLevel(str, enum.Enum):
    """Clinical referral urgency classification."""

    ROUTINE = "ROUTINE"
    URGENT = "URGENT"
    EMERGENCY = "EMERGENCY"
    CRITICAL = "CRITICAL"


class ReferralStatus(str, enum.Enum):
    """16-stage patient referral coordination lifecycle statuses."""

    CONVERSATION_STARTED = "CONVERSATION_STARTED"
    INFORMATION_COLLECTION = "INFORMATION_COLLECTION"
    INFORMATION_VALIDATION = "INFORMATION_VALIDATION"
    REFERRAL_DRAFT = "REFERRAL_DRAFT"
    DOCUMENT_GENERATION = "DOCUMENT_GENERATION"
    DOCUMENT_PREVIEW = "DOCUMENT_PREVIEW"
    HOSPITAL_MATCHING = "HOSPITAL_MATCHING"
    LIAISON_CONFIRMATION = "LIAISON_CONFIRMATION"
    REFERRAL_SUBMITTED = "REFERRAL_SUBMITTED"
    RECEIVING_HOSPITAL_REVIEW = "RECEIVING_HOSPITAL_REVIEW"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    ADDITIONAL_INFO_REQUESTED = "ADDITIONAL_INFO_REQUESTED"
    ALTERNATIVE_COORDINATION = "ALTERNATIVE_COORDINATION"
    APPOINTMENT_CONFIRMED = "APPOINTMENT_CONFIRMED"
    TRANSFER_COORDINATED = "TRANSFER_COORDINATED"
    HANDOVER = "HANDOVER"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class DestinationAttemptStatus(str, enum.Enum):
    """Outcome state for an individual receiving hospital routing attempt."""

    PROPOSED = "PROPOSED"
    SUBMITTED = "SUBMITTED"
    UNDER_REVIEW = "UNDER_REVIEW"
    ADDITIONAL_INFO_REQUESTED = "ADDITIONAL_INFO_REQUESTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    SUPERSEDED = "SUPERSEDED"
    WITHDRAWN = "WITHDRAWN"


class ReferralDecision(str, enum.Enum):
    """Receiving hospital review action types."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    ADDITIONAL_INFO_REQUESTED = "ADDITIONAL_INFO_REQUESTED"
    INFO_PROVIDED = "INFO_PROVIDED"
    NOTE = "NOTE"


class AppointmentStatus(str, enum.Enum):
    """Status of a confirmed receiving hospital appointment."""

    SCHEDULED = "SCHEDULED"
    CONFIRMED = "CONFIRMED"
    RESCHEDULED = "RESCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class TransferStatus(str, enum.Enum):
    """Status of physical patient transport and handover."""

    PLANNED = "PLANNED"
    DISPATCHED = "DISPATCHED"
    IN_TRANSIT = "IN_TRANSIT"
    ARRIVED = "ARRIVED"
    HANDOVER_COMPLETE = "HANDOVER_COMPLETE"
    CANCELLED = "CANCELLED"


# Shared SQLAlchemy native PostgreSQL Enum definitions
DATA_ORIGIN_ENUM = SAEnum(DataOrigin, name="data_origin", native_enum=True, validate_strings=True)
USER_ROLE_ENUM = SAEnum(UserRole, name="user_role", native_enum=True, validate_strings=True)
LIAISON_ROLE_ENUM = SAEnum(LiaisonRole, name="liaison_role", native_enum=True, validate_strings=True)
RESOURCE_TYPE_ENUM = SAEnum(ResourceType, name="resource_type", native_enum=True, validate_strings=True)
RESOURCE_AVAILABILITY_ENUM = SAEnum(
    ResourceAvailabilityStatus,
    name="resource_availability_status",
    native_enum=True,
    validate_strings=True,
)
VERIFICATION_STATUS_ENUM = SAEnum(
    VerificationStatus, name="verification_status", native_enum=True, validate_strings=True
)
CONVERSATION_STATUS_ENUM = SAEnum(
    ConversationStatus, name="conversation_status", native_enum=True, validate_strings=True
)
DRAFT_EXTRACTION_STATUS_ENUM = SAEnum(
    DraftExtractionStatus,
    name="draft_extraction_status",
    native_enum=True,
    validate_strings=True,
)
MESSAGE_ROLE_ENUM = SAEnum(MessageRole, name="message_role", native_enum=True, validate_strings=True)
URGENCY_LEVEL_ENUM = SAEnum(UrgencyLevel, name="urgency_level", native_enum=True, validate_strings=True)
REFERRAL_STATUS_ENUM = SAEnum(ReferralStatus, name="referral_status", native_enum=True, validate_strings=True)
DESTINATION_ATTEMPT_STATUS_ENUM = SAEnum(
    DestinationAttemptStatus,
    name="destination_attempt_status",
    native_enum=True,
    validate_strings=True,
)
REFERRAL_DECISION_ENUM = SAEnum(
    ReferralDecision, name="referral_decision", native_enum=True, validate_strings=True
)
APPOINTMENT_STATUS_ENUM = SAEnum(
    AppointmentStatus, name="appointment_status", native_enum=True, validate_strings=True
)
TRANSFER_STATUS_ENUM = SAEnum(TransferStatus, name="transfer_status", native_enum=True, validate_strings=True)
