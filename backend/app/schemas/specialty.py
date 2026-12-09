"""Super Admin canonical specialty catalog Pydantic schemas."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.hospital import Specialty
from app.utils.normalization import (
    normalize_entity_code,
    normalize_optional_text,
    validate_required_text,
)


class SpecialtySummary(BaseModel):
    """Concise canonical specialty metadata embedded in department and detail responses."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    category: str | None = None
    is_active: bool


class SpecialtyDetailResponse(SpecialtySummary):
    """Complete canonical specialty record returned to Super Admin endpoints."""

    description: str | None = None
    created_at: datetime
    updated_at: datetime
    department_count: int = 0


class SpecialtyCreateRequest(BaseModel):
    """Request payload for creating a canonical medical specialty."""

    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=2, max_length=150)
    category: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        """Normalize and validate uppercase specialty code."""
        return normalize_entity_code(value, field_label="Specialty code")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Ensure specialty name is non-blank after trimming."""
        return validate_required_text(value, min_length=2)

    @field_validator("category", "description")
    @classmethod
    def normalize_optional_fields(cls, value: str | None) -> str | None:
        """Strip optional string fields cleanly."""
        return normalize_optional_text(value)


class SpecialtyUpdateRequest(BaseModel):
    """Partial update payload for editing canonical specialty details."""

    code: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=2, max_length=150)
    category: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None) -> str | None:
        """Normalize and validate specialty code when provided."""
        if value is None:
            return None
        return normalize_entity_code(value, field_label="Specialty code")

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        """Ensure specialty name is non-blank when provided."""
        if value is None:
            return None
        return validate_required_text(value, min_length=2)

    @field_validator("category", "description")
    @classmethod
    def normalize_optional_fields(cls, value: str | None) -> str | None:
        """Strip optional string fields cleanly."""
        return normalize_optional_text(value)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "SpecialtyUpdateRequest":
        """Reject explicit null values for non-nullable specialty fields."""
        if "code" in self.model_fields_set and self.code is None:
            raise ValueError("Specialty code cannot be null.")
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Specialty name cannot be null.")
        return self


class SpecialtyStatusUpdateRequest(BaseModel):
    """Activate or deactivate a canonical specialty."""

    is_active: bool


def build_specialty_detail_response(
    specialty: Specialty,
    *,
    department_count: int = 0,
) -> SpecialtyDetailResponse:
    """Construct a SpecialtyDetailResponse from a Specialty ORM instance."""
    base = SpecialtySummary.model_validate(specialty)
    return SpecialtyDetailResponse(
        **base.model_dump(),
        description=specialty.description,
        created_at=specialty.created_at,
        updated_at=specialty.updated_at,
        department_count=department_count,
    )
