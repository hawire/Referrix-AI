"""Pydantic schemas for Phase 8 referral document generation and downloads."""

from datetime import datetime
import uuid

from pydantic import BaseModel, Field


class ReferralDocumentGenerateRequest(BaseModel):
    """Optional overrides supplied by a liaison when generating a PDF referral packet."""

    title: str | None = Field(default=None, min_length=3, max_length=255)


class ReferralDocumentSummaryResponse(BaseModel):
    """Metadata describing a single versioned referral PDF artifact."""

    id: uuid.UUID
    referral_id: uuid.UUID | None = None
    draft_id: uuid.UUID | None = None
    version: int
    source_draft_version: int | None = None
    document_type: str
    title: str
    content_format: str
    checksum_sha256: str | None = None
    file_size_bytes: int | None = None
    generated_by_user_id: uuid.UUID | None = None
    generated_by_name: str | None = None
    is_current: bool
    is_outdated: bool
    outdated_reason: str | None = None
    reference_number: str
    created_at: datetime
    updated_at: datetime


class ReferralDocumentListResponse(BaseModel):
    """Collection of generated document versions for a referral or draft."""

    items: list[ReferralDocumentSummaryResponse]
    total: int
    current_draft_version: int | None = None
    has_current_document: bool
    is_current_outdated: bool
