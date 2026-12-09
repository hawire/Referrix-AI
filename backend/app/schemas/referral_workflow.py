"""Pydantic schemas for Phases 10-11 referral submission, receiving review, and alternative rerouting."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, Field

from app.models.enums import (
    DestinationAttemptStatus,
    LiaisonRole,
    ReferralDecision,
    ReferralStatus,
    UrgencyLevel,
)
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse
from app.schemas.coordination import AppointmentResponse, TransferResponse
from app.schemas.document import ReferralDocumentSummaryResponse
from app.schemas.extraction import StructuredReferralData
from app.schemas.matching import HospitalMatchResponse


class ReferralSubmitRequest(BaseModel):
    """Confirmed referring liaison request to submit a curated draft as a formal referral."""

    draft_id: uuid.UUID
    destination_hospital_id: uuid.UUID
    confirm_information: bool
    match_score: float | None = Field(default=None, ge=0.0, le=100.0)
    match_rationale: dict[str, Any] | None = None
    submission_notes: str | None = Field(default=None, max_length=1000)


class ReceivingDecisionRequest(BaseModel):
    """Receiving liaison review action on an incoming referral."""

    decision: ReferralDecision
    reason: str | None = Field(default=None, max_length=2000)
    requested_information: dict[str, Any] | None = None


class ReferringProvideInfoRequest(BaseModel):
    """Referring liaison response supplying requested additional clinical clarification."""

    response_note: str = Field(min_length=3, max_length=3000)


class ReferralCancelRequest(BaseModel):
    """Authorized referring liaison cancellation of a non-terminal referral."""

    reason: str = Field(min_length=3, max_length=1000)


class ReferralRerouteRequest(BaseModel):
    """Confirmed Phase 11 alternative hospital routing request."""

    new_destination_hospital_id: uuid.UUID
    change_reason: str = Field(min_length=3, max_length=1000)
    confirm_reroute: bool
    match_score: float | None = Field(default=None, ge=0.0, le=100.0)
    match_rationale: dict[str, Any] | None = None


class DestinationAttemptResponse(BaseModel):
    """History entry for a hospital destination coordination attempt."""

    id: uuid.UUID
    referral_id: uuid.UUID
    receiving_hospital_id: uuid.UUID
    receiving_hospital_name: str
    receiving_hospital_code: str
    attempt_number: int
    status: DestinationAttemptStatus
    match_score: float | None = None
    match_rationale: dict[str, Any] | None = None
    change_reason: str | None = None
    is_active_attempt: bool
    submitted_at: datetime | None = None
    decided_at: datetime | None = None
    created_at: datetime


class ReferralDecisionResponseItem(BaseModel):
    """Recorded receiving review response or clarification entry."""

    id: uuid.UUID
    referral_id: uuid.UUID
    destination_attempt_id: uuid.UUID | None = None
    hospital_id: uuid.UUID
    hospital_code: str
    hospital_name: str
    responder_user_id: uuid.UUID
    responder_name: str
    decision: ReferralDecision
    reason: str | None = None
    requested_information: dict[str, Any] | None = None
    verified_resources_snapshot: dict[str, Any] | None = None
    responded_at: datetime


class ReferralTimelineEventResponse(BaseModel):
    """Audit / workflow timeline entry attached to a referral."""

    id: uuid.UUID
    action: str
    outcome: str
    actor_name: str | None = None
    hospital_code: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class ReferralSummaryResponse(BaseModel):
    """Concise hospital-scoped referral record for referring/receiving queues."""

    id: uuid.UUID
    referral_code: str
    draft_id: uuid.UUID | None = None
    referring_hospital: HospitalSummary
    current_receiving_hospital: HospitalSummary | None = None
    required_specialty_id: uuid.UUID | None = None
    required_specialty_name: str | None = None
    status: ReferralStatus
    urgency_level: UrgencyLevel
    patient_synthetic_ref: str
    clinical_summary: str
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    created_by_user_id: uuid.UUID
    created_by_name: str | None = None
    attempts_count: int = 0
    documents_count: int = 0
    updated_at: datetime
    created_at: datetime


class ReferralListResponse(BaseModel):
    """Paginated scoped referral listing."""

    items: list[ReferralSummaryResponse]
    total: int
    limit: int
    offset: int
    has_more: bool
    selected_hospital: HospitalSummary
    active_assignments: list[LiaisonAssignmentResponse]
    role_scope: LiaisonRole


class ReferralDetailResponse(BaseModel):
    """Full authorized referral workspace view across Phases 8-12."""

    id: uuid.UUID
    referral_code: str
    draft_id: uuid.UUID | None = None
    conversation_id: uuid.UUID | None = None
    referring_hospital: HospitalSummary
    current_receiving_hospital: HospitalSummary | None = None
    required_specialty_id: uuid.UUID | None = None
    required_specialty_name: str | None = None
    status: ReferralStatus
    urgency_level: UrgencyLevel
    patient_synthetic_ref: str
    clinical_summary: str
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    created_by_user_id: uuid.UUID
    created_by_name: str | None = None
    structured_data: StructuredReferralData | None = None
    documents: list[ReferralDocumentSummaryResponse]
    destination_attempts: list[DestinationAttemptResponse]
    responses: list[ReferralDecisionResponseItem]
    appointments: list[AppointmentResponse]
    transfers: list[TransferResponse]
    timeline: list[ReferralTimelineEventResponse]
    allowed_next_actions: list[str]
    created_at: datetime
    updated_at: datetime


class AlternativeMatchResponse(BaseModel):
    """Phase 11 alternative destination candidates paired with current failure context."""

    referral_id: uuid.UUID
    referral_code: str
    current_status: ReferralStatus
    prior_attempts_count: int
    excluded_hospital_ids: list[uuid.UUID]
    reason_for_alternative: str
    matching: HospitalMatchResponse
