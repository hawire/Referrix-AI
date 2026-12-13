"""Authentication and user profile Pydantic schemas."""

from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr

from app.models.enums import DataOrigin, LiaisonRole, UserRole
from app.schemas.department import DepartmentSummary


class HospitalSummary(BaseModel):
    """Concise registered hospital metadata returned in profile and overview responses."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    city: str
    region: str | None = None
    facility_level: str | None = None
    is_active: bool
    is_demo_seed: bool
    data_origin: DataOrigin


class LiaisonAssignmentResponse(BaseModel):
    """Hospital liaison responsibility assignment."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    hospital_id: uuid.UUID
    department_id: uuid.UUID | None = None
    liaison_role: LiaisonRole
    is_primary: bool
    is_active: bool
    assigned_by_user_id: uuid.UUID | None = None
    assigned_at: datetime
    created_at: datetime | None = None
    updated_at: datetime | None = None
    hospital: HospitalSummary | None = None
    department: DepartmentSummary | None = None


class UserProfileResponse(BaseModel):
    """Authenticated or managed user profile (never includes password hashes)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    phone: str | None = None
    primary_hospital_id: uuid.UUID | None = None
    primary_hospital: HospitalSummary | None = None
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime
    liaison_assignments: list[LiaisonAssignmentResponse] = []


class LoginRequest(BaseModel):
    """Email and password login payload."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class TokenResponse(BaseModel):
    """JWT access-token payload returned on successful authentication."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    expires_at: datetime
    user: UserProfileResponse


class LogoutResponse(BaseModel):
    """Confirmation payload returned after server-audited logout."""

    message: str


class SuperAdminBootstrapRequest(BaseModel):
    """Temporary one-time Super Admin bootstrap request (password masked via SecretStr)."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: SecretStr


class SuperAdminBootstrapResponse(BaseModel):
    """Non-sensitive confirmation returned after initializing the first Super Admin."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: UserRole
    created_at: datetime
