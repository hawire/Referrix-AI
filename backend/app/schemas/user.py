"""Super Admin user management and liaison assignment Pydantic schemas."""

from typing import Literal
import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.models.enums import LiaisonRole, UserRole
from app.utils.normalization import normalize_optional_text, validate_required_text


class CreateLiaisonUserRequest(BaseModel):
    """Request payload for creating a hospital liaison account."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=10, max_length=256)
    role: Literal[UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON]
    phone: str | None = Field(default=None, max_length=50)
    primary_hospital_id: uuid.UUID | None = None
    primary_department_id: uuid.UUID | None = None
    create_primary_assignment: bool = True

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        """Ensure full name contains non-whitespace characters."""
        return validate_required_text(value, min_length=2)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        """Strip optional phone strings cleanly."""
        return normalize_optional_text(value)

    @model_validator(mode="after")
    def validate_department_requires_hospital(self) -> "CreateLiaisonUserRequest":
        """Reject initial department selection without a primary hospital."""
        if self.primary_department_id is not None and self.primary_hospital_id is None:
            raise ValueError(
                "primary_hospital_id is required when primary_department_id is specified."
            )
        return self


class UpdateLiaisonUserRequest(BaseModel):
    """Partial update payload for managing a hospital liaison profile and role."""

    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    phone: str | None = Field(default=None, max_length=50)
    role: Literal[UserRole.REFERRING_LIAISON, UserRole.RECEIVING_LIAISON] | None = None

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str | None) -> str | None:
        """Ensure provided full name is non-blank after trimming."""
        if value is None:
            return None
        return validate_required_text(value, min_length=2)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        """Strip optional phone strings cleanly."""
        return normalize_optional_text(value)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "UpdateLiaisonUserRequest":
        """Reject explicit null values for non-nullable user fields."""
        for field_name in ("email", "full_name", "role"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        return self


class AssignHospitalRequest(BaseModel):
    """Assign or clear a user's primary hospital association."""

    hospital_id: uuid.UUID | None = None


class CreateLiaisonAssignmentRequest(BaseModel):
    """Assign a hospital liaison responsibility to an existing user."""

    hospital_id: uuid.UUID
    liaison_role: LiaisonRole
    department_id: uuid.UUID | None = None
    is_primary: bool = True


class UpdateLiaisonAssignmentRequest(BaseModel):
    """Partial update payload for modifying an existing hospital liaison assignment."""

    hospital_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    liaison_role: LiaisonRole | None = None
    is_primary: bool | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_assignment_fields(self) -> "UpdateLiaisonAssignmentRequest":
        """Reject null non-nullable fields and primary+inactive state combinations."""
        for field_name in ("hospital_id", "liaison_role", "is_primary", "is_active"):
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        if (
            "is_active" in self.model_fields_set
            and self.is_active is False
            and "is_primary" in self.model_fields_set
            and self.is_primary is True
        ):
            raise ValueError("An inactive assignment cannot be marked as primary.")
        return self


class UpdateAccountStatusRequest(BaseModel):
    """Activate or deactivate a user account."""

    is_active: bool


class UpdateAssignmentStatusRequest(BaseModel):
    """Activate or deactivate a hospital liaison assignment."""

    is_active: bool
