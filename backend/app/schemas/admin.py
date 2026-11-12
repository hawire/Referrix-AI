"""Super Admin network overview and audit activity Pydantic schemas."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict

from app.schemas.auth import HospitalSummary


class AuditLogEntryResponse(BaseModel):
    """Serialized audit log record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    hospital_id: uuid.UUID | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    outcome: str
    details: dict[str, Any] | None = None
    created_at: datetime


class NetworkOverviewStats(BaseModel):
    """Real database-backed counts for the Super Admin overview."""

    total_hospitals: int
    active_hospitals: int
    demo_seed_hospitals: int
    total_users: int
    active_users: int
    super_admins: int
    referring_liaisons: int
    receiving_liaisons: int
    active_liaison_assignments: int
    total_audit_events: int


class AdminOverviewResponse(BaseModel):
    """Complete Super Admin dashboard overview payload."""

    stats: NetworkOverviewStats
    hospitals: list[HospitalSummary]
    recent_audit_logs: list[AuditLogEntryResponse]
