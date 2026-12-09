"""Super Admin hospital department management Pydantic schemas."""

from datetime import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.hospital import HospitalDepartment
from app.schemas.specialty import SpecialtySummary
from app.utils.normalization import (
    normalize_entity_code,
    normalize_optional_text,
    validate_required_text,
)


def _normalize_optional_department_code(value: str | None) -> str | None:
    """Normalize optional department code, converting blank strings to None."""
    cleaned = normalize_optional_text(value)
    if cleaned is None:
        return None
    return normalize_entity_code(cleaned, field_label="Department code")


class DepartmentSummary(BaseModel):
    """Concise hospital department metadata embedded in assignment and detail responses."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hospital_id: uuid.UUID
    specialty_id: uuid.UUID | None = None
    name: str
    code: str | None = None
    is_active: bool


class HospitalDepartmentDetailResponse(DepartmentSummary):
    """Complete hospital department record returned to Super Admin endpoints."""

    specialty: SpecialtySummary | None = None
    description: str | None = None
    is_demo_data: bool
    created_at: datetime
    updated_at: datetime
    active_liaison_count: int = 0
    resource_count: int = 0


class HospitalDepartmentCreateRequest(BaseModel):
    """Request payload for creating an operational department within a hospital."""

    name: str = Field(min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=64)
    specialty_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Ensure department name is non-blank after trimming."""
        return validate_required_text(value, min_length=2)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None) -> str | None:
        """Normalize optional department code."""
        return _normalize_optional_department_code(value)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        """Strip optional description text cleanly."""
        return normalize_optional_text(value)


class HospitalDepartmentUpdateRequest(BaseModel):
    """Partial update payload for editing hospital department details or specialty link."""

    name: str | None = Field(default=None, min_length=2, max_length=150)
    code: str | None = Field(default=None, max_length=64)
    specialty_id: uuid.UUID | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        """Ensure department name is non-blank when provided."""
        if value is None:
            return None
        return validate_required_text(value, min_length=2)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None) -> str | None:
        """Normalize optional department code when provided."""
        return _normalize_optional_department_code(value)

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        """Strip optional description text cleanly."""
        return normalize_optional_text(value)

    @model_validator(mode="after")
    def reject_null_required_fields(self) -> "HospitalDepartmentUpdateRequest":
        """Reject explicit null values for non-nullable department fields."""
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("Department name cannot be null.")
        return self


class HospitalDepartmentStatusUpdateRequest(BaseModel):
    """Activate or deactivate a hospital department."""

    is_active: bool


def build_department_detail_response(
    department: HospitalDepartment,
    *,
    active_liaison_count: int = 0,
    resource_count: int = 0,
) -> HospitalDepartmentDetailResponse:
    """Construct a HospitalDepartmentDetailResponse from ORM state and aggregate counts."""
    specialty_summary = (
        SpecialtySummary.model_validate(department.specialty)
        if department.specialty is not None
        else None
    )
    return HospitalDepartmentDetailResponse(
        id=department.id,
        hospital_id=department.hospital_id,
        specialty_id=department.specialty_id,
        specialty=specialty_summary,
        name=department.name,
        code=department.code,
        description=department.description,
        is_active=department.is_active,
        is_demo_data=department.is_demo_data,
        created_at=department.created_at,
        updated_at=department.updated_at,
        active_liaison_count=active_liaison_count,
        resource_count=resource_count,
    )
