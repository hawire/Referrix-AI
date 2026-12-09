"""Pydantic contracts for manual referral creation and optional AI clinical document upload."""

import uuid

from pydantic import BaseModel, Field

from app.models.enums import UrgencyLevel
from app.schemas.extraction import ReferralDraftDetailResponse
from app.schemas.matching import HospitalMatchResponse


class ManualReferralDraftUpsertRequest(BaseModel):
    """Structured manual referral draft payload independent of any AI chatbot or API key."""

    hospital_id: uuid.UUID | None = None

    # Patient Information
    patient_full_name: str | None = Field(default=None, max_length=200)
    patient_id: str | None = Field(default=None, max_length=120)
    age: str | None = Field(default=None, max_length=64)
    date_of_birth: str | None = Field(default=None, max_length=32)
    sex: str | None = Field(default=None, max_length=32)
    phone_number: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, max_length=400)

    # Clinical Information
    chief_complaint: str | None = Field(default=None, max_length=1200)
    presenting_symptoms: list[str] | None = None
    symptom_duration: str | None = Field(default=None, max_length=300)
    symptom_onset: str | None = Field(default=None, max_length=300)
    relevant_medical_history: list[str] | None = None
    relevant_surgical_history: list[str] | None = None
    examination_findings: str | None = Field(default=None, max_length=1200)
    clinical_observations: str | None = Field(default=None, max_length=1200)
    working_diagnosis: str | None = Field(default=None, max_length=1200)

    # Vital Signs
    blood_pressure: str | None = Field(default=None, max_length=64)
    heart_rate: str | None = Field(default=None, max_length=64)
    respiratory_rate: str | None = Field(default=None, max_length=64)
    temperature: str | None = Field(default=None, max_length=64)
    oxygen_saturation: str | None = Field(default=None, max_length=64)
    weight: str | None = Field(default=None, max_length=64)
    height: str | None = Field(default=None, max_length=64)

    # Investigations & Treatment
    laboratory_results: list[str] | None = None
    imaging_results: list[str] | None = None
    other_investigations: list[str] | None = None
    current_medications: list[str] | None = None
    known_allergies: list[str] | None = None
    treatment_already_provided: str | None = Field(default=None, max_length=1200)

    # Referral Information (referring_hospital_id is strictly derived server-side)
    referring_clinician: str | None = Field(default=None, max_length=200)
    referral_reason: str | None = Field(default=None, max_length=1200)
    requested_specialty: str | None = Field(default=None, max_length=150)
    requested_department: str | None = Field(default=None, max_length=150)
    requested_service: str | None = Field(default=None, max_length=150)
    required_procedures: list[str] | None = None
    required_equipment: list[str] | None = None
    urgency_level: UrgencyLevel | None = None
    relevant_clinical_context: str | None = Field(default=None, max_length=1200)
    destination_hospital_id: uuid.UUID | None = None


class DocumentExtractionUploadRequest(BaseModel):
    """JSON payload carrying an uploaded clinical document for optional AI extraction."""

    filename: str = Field(min_length=1, max_length=255)
    mime_type: str | None = Field(default=None, max_length=120)
    content_base64: str = Field(min_length=1, max_length=8_000_000)
    draft_id: uuid.UUID | None = None
    hospital_id: uuid.UUID | None = None


class DocumentExtractionResultResponse(BaseModel):
    """Structured result from optional AI clinical document upload & extraction."""

    draft: ReferralDraftDetailResponse
    filename: str
    extracted_summary: str
    missing_fields: list[str]
    clarification_questions: list[str]
    recommended_hospitals: HospitalMatchResponse | None = None
    ai_provider_used: str
    ai_model_used: str
    advisory_notice: str = (
        "Optional AI document extraction only. Review, edit, and confirm all extracted fields before submitting."
    )
