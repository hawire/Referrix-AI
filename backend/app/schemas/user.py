"""Super Admin user management and liaison assignment Pydantic schemas."""

from typing import Literal
import uuid

from pydantic import BaseModel, Field, EmailStr

from app.models.enums import LiaisonRole, UserRole


class CreateLiaisonUserRequest(BaseModel):
    """Request payload for creating a hospital liaison account."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=10, max_length=256)
    role: Literal[UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON]
    phone: str | None = Field(default=None, max_length=50)
    primary_hospital_id: uuid.UUID | None = None
    create_primary_assignment: bool = True


class AssignHospitalRequest(BaseModel):
    """Assign or clear a user's primary hospital association."""

    hospital_id: uuid.UUID | None = None


class CreateLiaisonAssignmentRequest(BaseModel):
    """Assign a hospital liaison responsibility to an existing user."""

    hospital_id: uuid.UUID
    liaison_role: LiaisonRole
    department_id: uuid.UUID | None = None
    is_primary: bool = True


class UpdateAccountStatusRequest(BaseModel):
    """Activate or deactivate a user account."""

    is_active: bool


class UpdateAssignmentStatusRequest(BaseModel):
    """Activate or deactivate a hospital liaison assignment."""

    is_active: bool
