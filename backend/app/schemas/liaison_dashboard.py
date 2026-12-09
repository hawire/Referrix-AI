"""Pydantic response schemas for Referring and Receiving Liaison dashboards."""

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel

from app.models.enums import ReferralStatus, UrgencyLevel
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse, UserProfileResponse


class ReferralStatusCount(BaseModel):
    """Aggregated referral count for a single lifecycle status."""

    status: ReferralStatus
    label: str
    count: int


class ReferralActivityItem(BaseModel):
    """Hospital-scoped recent referral summary without exposing sensitive clinical prose."""

    id: uuid.UUID
    referral_code: str
    status: ReferralStatus
    urgency_level: UrgencyLevel
    counterpart_hospital: HospitalSummary | None = None
    required_specialty_name: str | None = None
    submitted_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    is_demo_data: bool


class ReferringDashboardStats(BaseModel):
    """Aggregated referral counters for a referring hospital."""

    total_referrals: int
    pending_referrals: int
    accepted_referrals: int
    rejected_referrals: int
    completed_referrals: int
    cancelled_referrals: int


class ReceivingDashboardStats(BaseModel):
    """Aggregated incoming referral counters for a receiving hospital."""

    total_incoming_referrals: int
    pending_incoming_referrals: int
    accepted_referrals: int
    rejected_referrals: int
    completed_referrals: int
    cancelled_referrals: int


class ReferringDashboardResponse(BaseModel):
    """Complete hospital-scoped Referring Liaison dashboard payload."""

    dashboard_role: Literal["REFERRING"] = "REFERRING"
    liaison: UserProfileResponse
    selected_hospital: HospitalSummary
    active_assignments: list[LiaisonAssignmentResponse]
    stats: ReferringDashboardStats
    status_distribution: list[ReferralStatusCount]
    recent_activity: list[ReferralActivityItem]
    referral_data_available: bool
    availability_notice: str | None = None


class ReceivingDashboardResponse(BaseModel):
    """Complete hospital-scoped Receiving Liaison dashboard payload."""

    dashboard_role: Literal["RECEIVING"] = "RECEIVING"
    liaison: UserProfileResponse
    selected_hospital: HospitalSummary
    active_assignments: list[LiaisonAssignmentResponse]
    stats: ReceivingDashboardStats
    status_distribution: list[ReferralStatusCount]
    recent_activity: list[ReferralActivityItem]
    referral_data_available: bool
    availability_notice: str | None = None
