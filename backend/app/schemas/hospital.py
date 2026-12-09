"""Super Admin hospital management Pydantic schemas."""

from datetime import datetime
import uuid

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.auth import HospitalSummary
from app.utils.normalization import (
    ENTITY_CODE_PATTERN,
    normalize_entity_code,
    normalize_optional_text,
)

HOSPITAL_CODE_PATTERN = ENTITY_CODE_PATTERN


def _normalize_optional_text(value: str | None) -> str | None:
    """Strip whitespace from optional text values, converting blank strings to None."""
    return normalize_optional_text(value)


def _normalize_hospital_code(value: str) -> str:
    """Normalize and validate an uppercase hospital code."""
    return normalize_entity_code(value, field_label="Hospital code")


class HospitalDetailResponse(HospitalSummary):
    """Complete hospital record returned to Super Admin endpoints."""

    country: str
    address: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    department_count: int = 0
    active_liaison_count: int = 0


class HospitalCreateRequest(BaseModel):
    """Request payload for registering a new hospital facility."""

    code: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=3, max_length=255)
    city: str = Field(min_length=2, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    country: str = Field(default="Ethiopia", min_length=2, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    facility_level: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=50)
    contact_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str) -> str:
        """Normalize and validate hospital code."""
        return _normalize_hospital_code(value)

    @field_validator("name", "city", "country")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        """Ensure required text fields are non-blank after trimming."""
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field must contain at least 2 non-whitespace characters.")
        return cleaned

    @field_validator("contact_email", mode="before")
    @classmethod
    def normalize_blank_email(cls, value: object) -> object:
        """Treat blank email strings as None before EmailStr validation."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("region", "address", "facility_level", "contact_phone", "notes")
    @classmethod
    def normalize_optional_fields(cls, value: str | None) -> str | None:
        """Strip optional string fields cleanly."""
        return _normalize_optional_text(value)


class HospitalUpdateRequest(BaseModel):
    """Partial update payload for editing registered hospital details."""

    code: str | None = Field(default=None, min_length=2, max_length=64)
    name: str | None = Field(default=None, min_length=3, max_length=255)
    city: str | None = Field(default=None, min_length=2, max_length=120)
    region: str | None = Field(default=None, max_length=120)
    country: str | None = Field(default=None, min_length=2, max_length=100)
    address: str | None = Field(default=None, max_length=500)
    facility_level: str | None = Field(default=None, max_length=120)
    contact_phone: str | None = Field(default=None, max_length=50)
    contact_email: EmailStr | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("code")
    @classmethod
    def validate_code(cls, value: str | None) -> str | None:
        """Normalize and validate hospital code when provided."""
        if value is None:
            return None
        return _normalize_hospital_code(value)

    @field_validator("name", "city", "country")
    @classmethod
    def validate_non_blank_when_set(cls, value: str | None) -> str | None:
        """Ensure explicitly updated required fields are not blank."""
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("contact_email", mode="before")
    @classmethod
    def normalize_blank_email(cls, value: object) -> object:
        """Treat blank email strings as None before EmailStr validation."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("region", "address", "facility_level", "contact_phone", "notes")
    @classmethod
    def normalize_optional_fields(cls, value: str | None) -> str | None:
        """Strip optional string fields cleanly."""
        return _normalize_optional_text(value)


class HospitalStatusUpdateRequest(BaseModel):
    """Activate or deactivate a hospital."""

    is_active: bool


def build_hospital_detail_response(
    hospital: object,
    *,
    department_count: int = 0,
    active_liaison_count: int = 0,
) -> HospitalDetailResponse:
    """Construct a HospitalDetailResponse from a Hospital ORM instance and counts."""
    base = HospitalSummary.model_validate(hospital)
    return HospitalDetailResponse(
        **base.model_dump(),
        country=getattr(hospital, "country"),
        address=getattr(hospital, "address"),
        contact_phone=getattr(hospital, "contact_phone"),
        contact_email=getattr(hospital, "contact_email"),
        notes=getattr(hospital, "notes"),
        created_at=getattr(hospital, "created_at"),
        updated_at=getattr(hospital, "updated_at"),
        department_count=department_count,
        active_liaison_count=active_liaison_count,
    )
