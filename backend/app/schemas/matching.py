"""Pydantic schemas for Phase 9 hospital resource verification and deterministic hospital matching."""

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field, model_validator

from app.models.enums import ResourceAvailabilityStatus, ResourceType, UrgencyLevel, VerificationStatus
from app.schemas.auth import HospitalSummary


class HospitalResourceCreateRequest(BaseModel):
    """Payload for registering verified or baseline capacity/equipment at a hospital."""

    department_id: uuid.UUID | None = None
    specialty_id: uuid.UUID | None = None
    resource_type: ResourceType
    name: str = Field(min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=64)
    total_capacity: int | None = Field(default=None, ge=0)
    available_capacity: int | None = Field(default=None, ge=0)
    unit: str | None = Field(default=None, max_length=50)
    availability_status: ResourceAvailabilityStatus = ResourceAvailabilityStatus.UNKNOWN
    verify_now: bool = False
    verification_notes: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def validate_capacity_bounds(self) -> "HospitalResourceCreateRequest":
        if (
            self.total_capacity is not None
            and self.available_capacity is not None
            and self.available_capacity > self.total_capacity
        ):
            raise ValueError("available_capacity cannot exceed total_capacity.")
        return self


class HospitalResourceUpdateRequest(BaseModel):
    """Payload for updating and optionally re-verifying a registered hospital resource."""

    department_id: uuid.UUID | None = None
    specialty_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    code: str | None = Field(default=None, max_length=64)
    total_capacity: int | None = Field(default=None, ge=0)
    available_capacity: int | None = Field(default=None, ge=0)
    unit: str | None = Field(default=None, max_length=50)
    availability_status: ResourceAvailabilityStatus | None = None
    verify_now: bool | None = None
    verification_notes: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class HospitalResourceResponse(BaseModel):
    """Hospital resource capacity item with explicit verification provenance."""

    id: uuid.UUID
    hospital_id: uuid.UUID
    department_id: uuid.UUID | None = None
    department_name: str | None = None
    specialty_id: uuid.UUID | None = None
    specialty_name: str | None = None
    resource_type: ResourceType
    name: str
    code: str | None = None
    total_capacity: int | None = None
    available_capacity: int | None = None
    unit: str | None = None
    availability_status: ResourceAvailabilityStatus
    verification_status: VerificationStatus
    is_verified: bool
    is_stale: bool
    is_demo_data: bool
    verified_by_user_id: uuid.UUID | None = None
    verified_by_name: str | None = None
    verified_at: datetime | None = None
    verification_notes: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class HospitalMatchRequest(BaseModel):
    """Query criteria for deterministic hospital capability and capacity matching."""

    draft_id: uuid.UUID | None = None
    referring_hospital_id: uuid.UUID | None = None
    required_specialty_id: uuid.UUID | None = None
    required_specialty_name: str | None = Field(default=None, max_length=150)
    urgency_level: UrgencyLevel | None = None
    required_resource_types: list[ResourceType] = Field(default_factory=list)
    preferred_city: str | None = Field(default=None, max_length=120)
    preferred_region: str | None = Field(default=None, max_length=120)
    exclude_hospital_ids: list[uuid.UUID] = Field(default_factory=list)
    include_unsuitable: bool = False


class MatchingFactorBreakdown(BaseModel):
    """Transparent component breakdown explaining every hospital match score."""

    specialty_department_score: float
    verified_resource_score: float
    capability_urgency_score: float
    geographic_suitability_score: float
    total_score: float


class HospitalMatchCandidate(BaseModel):
    """Ranked receiving hospital candidate with verified vs. unknown availability distinctions."""

    hospital: HospitalSummary
    availability_tier: Literal[
        "RECOMMENDED_VERIFIED",
        "LIMITED_CAPACITY",
        "UNVERIFIED_CAPACITY",
        "UNSUITABLE",
    ]
    match_score: float
    factor_breakdown: MatchingFactorBreakdown
    matching_specialties: list[str]
    matching_departments: list[str]
    verified_resources: list[HospitalResourceResponse]
    unknown_or_unverified_resources: list[HospitalResourceResponse]
    last_resource_updated_at: datetime | None = None
    match_reasons: list[str]
    warnings: list[str]
    missing_information: list[str]


class HospitalMatchResponse(BaseModel):
    """Ranked receiving hospital recommendations and documented scoring formula."""

    scoring_methodology: dict[str, int]
    required_specialty_name: str | None = None
    urgency_level: UrgencyLevel | None = None
    referring_hospital: HospitalSummary | None = None
    candidates: list[HospitalMatchCandidate]
    total_evaluated: int


class DraftSelectDestinationRequest(BaseModel):
    """Liaison confirmation of a selected destination hospital on a referral draft."""

    destination_hospital_id: uuid.UUID
    selection_notes: str | None = Field(default=None, max_length=500)
