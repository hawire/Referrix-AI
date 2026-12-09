"""Pydantic structured extraction schemas, vital-sign validators, and referral draft contracts."""

from datetime import date, datetime
import enum
import re
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.enums import DraftExtractionStatus, UrgencyLevel
from app.schemas.auth import HospitalSummary, LiaisonAssignmentResponse


class FieldCertainty(str, enum.Enum):
    """Extraction certainty reflecting how explicitly information appeared in conversation text."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    UNCERTAIN = "UNCERTAIN"


class FieldVerificationStatus(str, enum.Enum):
    """Provenance and human-review status of an individual extracted referral field."""

    AI_EXTRACTED = "AI_EXTRACTED"
    MISSING = "MISSING"
    NEEDS_VERIFICATION = "NEEDS_VERIFICATION"
    CONFLICTING = "CONFLICTING"
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    HUMAN_CORRECTED = "HUMAN_CORRECTED"


class PatientSex(str, enum.Enum):
    """Controlled biological/administrative sex values when explicitly stated."""

    MALE = "MALE"
    FEMALE = "FEMALE"
    OTHER = "OTHER"
    UNKNOWN = "UNKNOWN"


class VitalMeasurementValue(BaseModel):
    """Validated vital sign measurement preserving unit and original supplied phrasing."""

    value: str = Field(min_length=1, max_length=64)
    unit: str = Field(min_length=1, max_length=32)
    original_text: str = Field(min_length=1, max_length=120)
    numeric_value: float | None = None
    systolic: int | None = None
    diastolic: int | None = None


_BP_RE = re.compile(r"^\s*(\d{2,3})\s*/\s*(\d{2,3})(?:\s*mm\s*hg)?\s*$", re.IGNORECASE)
_NUM_UNIT_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*(.*?)\s*$")
_PHONE_RE = re.compile(r"^[+0-9()\-\s]{6,32}$")
_DATE_YMD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_sex_value(raw: str | None) -> str | None:
    """Validate and normalize explicitly supplied sex string against PatientSex enum."""
    if raw is None:
        return None
    cleaned = raw.strip().upper()
    if not cleaned:
        return None
    aliases = {
        "M": "MALE",
        "MAN": "MALE",
        "BOY": "MALE",
        "F": "FEMALE",
        "WOMAN": "FEMALE",
        "GIRL": "FEMALE",
    }
    normalized = aliases.get(cleaned, cleaned)
    try:
        return PatientSex(normalized).value
    except ValueError as exc:
        allowed = ", ".join(s.value for s in PatientSex)
        raise ValueError(f"Invalid sex value '{raw}'. Allowed values: {allowed}.") from exc


def validate_date_of_birth_value(raw: str | None) -> str | None:
    """Validate ISO YYYY-MM-DD date of birth when provided."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if not _DATE_YMD_RE.match(cleaned):
        raise ValueError("date_of_birth must be formatted as YYYY-MM-DD.")
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError("date_of_birth is not a valid calendar date.") from exc
    if parsed > date.today() or parsed.year < 1900:
        raise ValueError("date_of_birth must be a plausible historical date (1900 to today).")
    return cleaned


def validate_phone_value(raw: str | None) -> str | None:
    """Validate basic phone format when provided."""
    if raw is None:
        return None
    cleaned = " ".join(raw.strip().split())
    if not cleaned:
        return None
    if not _PHONE_RE.match(cleaned):
        raise ValueError("phone_number contains invalid characters or length.")
    return cleaned


def validate_vital_measurement(
    vital_key: str,
    raw: VitalMeasurementValue | dict[str, Any] | str | None,
) -> VitalMeasurementValue | None:
    """Parse and validate a vital sign measurement with physiologic bounds and units."""
    if raw is None:
        return None

    supplied_unit: str | None = None
    supplied_original: str | None = None
    if isinstance(raw, VitalMeasurementValue):
        raw_str = raw.value.strip()
        supplied_unit = raw.unit.strip()
        supplied_original = raw.original_text.strip()
    elif isinstance(raw, dict):
        raw_val = raw.get("value")
        if raw_val is None or not str(raw_val).strip():
            return None
        raw_str = str(raw_val).strip()
        supplied_unit = str(raw.get("unit") or "").strip() or None
        supplied_original = str(raw.get("original_text") or "").strip() or None
    elif isinstance(raw, str):
        raw_str = raw.strip()
        if not raw_str:
            return None
    else:
        raise ValueError(f"Unsupported type for vital sign '{vital_key}'.")

    original_text = (supplied_original or (f"{raw_str} {supplied_unit}".strip() if supplied_unit else raw_str))[:120]

    if vital_key == "blood_pressure":
        candidate = raw_str
        match = _BP_RE.match(candidate)
        if not match:
            raise ValueError(
                "Invalid blood_pressure format; expected systolic/diastolic mmHg such as '150/95'."
            )
        systolic = int(match.group(1))
        diastolic = int(match.group(2))
        if not (40 <= systolic <= 320) or not (20 <= diastolic <= 200) or systolic <= diastolic:
            raise ValueError(
                "Invalid blood_pressure values; systolic must exceed diastolic within physiologic mmHg range (40-320 / 20-200)."
            )
        normalized_value = f"{systolic}/{diastolic}"
        return VitalMeasurementValue(
            value=normalized_value,
            unit="mmHg",
            original_text=original_text,
            numeric_value=float(systolic),
            systolic=systolic,
            diastolic=diastolic,
        )

    num_match = _NUM_UNIT_RE.match(raw_str)
    if not num_match:
        raise ValueError(f"Invalid numeric format for {vital_key}: '{raw_str}'.")

    numeric = float(num_match.group(1))
    inline_unit = (num_match.group(2) or supplied_unit or "").strip()
    lowered_unit = inline_unit.lower()

    if vital_key == "heart_rate":
        if not (15 <= numeric <= 300):
            raise ValueError("heart_rate must be between 15 and 300 bpm.")
        if lowered_unit and lowered_unit not in {"bpm", "/min", "beats/min", "per min"}:
            raise ValueError(f"Invalid unit '{inline_unit}' for heart_rate; expected bpm.")
        formatted = str(int(numeric)) if numeric.is_integer() else f"{numeric:.1f}"
        return VitalMeasurementValue(
            value=formatted,
            unit="bpm",
            original_text=original_text,
            numeric_value=numeric,
        )

    if vital_key == "respiratory_rate":
        if not (4 <= numeric <= 80):
            raise ValueError("respiratory_rate must be between 4 and 80 breaths/min.")
        if lowered_unit and lowered_unit not in {"breaths/min", "/min", "rpm", "resp/min", "bpm"}:
            raise ValueError(f"Invalid unit '{inline_unit}' for respiratory_rate; expected breaths/min.")
        formatted = str(int(numeric)) if numeric.is_integer() else f"{numeric:.1f}"
        return VitalMeasurementValue(
            value=formatted,
            unit="breaths/min",
            original_text=original_text,
            numeric_value=numeric,
        )

    if vital_key == "temperature":
        clean_unit = lowered_unit.replace("°", "").replace("deg", "").strip()
        if clean_unit in {"f", "fahrenheit"}:
            if not (77.0 <= numeric <= 113.0):
                raise ValueError("Fahrenheit temperature must be between 77.0 and 113.0 F.")
            unit = "F"
        else:
            if clean_unit and clean_unit not in {"c", "celsius"}:
                raise ValueError(f"Invalid temperature unit '{inline_unit}'; expected C or F.")
            if not (25.0 <= numeric <= 45.0):
                raise ValueError("Celsius temperature must be between 25.0 and 45.0 C.")
            unit = "C"
        formatted = f"{numeric:.1f}".rstrip("0").rstrip(".")
        return VitalMeasurementValue(
            value=formatted,
            unit=unit,
            original_text=original_text,
            numeric_value=numeric,
        )

    if vital_key == "oxygen_saturation":
        if not (30 <= numeric <= 100):
            raise ValueError("oxygen_saturation must be between 30 and 100%.")
        if lowered_unit and lowered_unit not in {"%", "percent", "spo2"}:
            raise ValueError(f"Invalid unit '{inline_unit}' for oxygen_saturation; expected %.")
        formatted = str(int(numeric)) if numeric.is_integer() else f"{numeric:.1f}"
        return VitalMeasurementValue(
            value=formatted,
            unit="%",
            original_text=original_text,
            numeric_value=numeric,
        )

    if vital_key == "weight":
        if lowered_unit in {"lb", "lbs", "pounds"}:
            kg = numeric * 0.45359237
            unit = "lbs"
        elif lowered_unit in {"g", "grams"}:
            kg = numeric / 1000.0
            unit = "g"
        else:
            if lowered_unit and lowered_unit not in {"kg", "kilograms"}:
                raise ValueError(f"Invalid unit '{inline_unit}' for weight; expected kg.")
            kg = numeric
            unit = "kg"
        if not (0.3 <= kg <= 500.0):
            raise ValueError("weight must fall within physiologic range (0.3 to 500 kg).")
        formatted = f"{numeric:.1f}".rstrip("0").rstrip(".")
        return VitalMeasurementValue(
            value=formatted,
            unit=unit,
            original_text=original_text,
            numeric_value=numeric,
        )

    if vital_key == "height":
        if lowered_unit in {"m", "meters"}:
            cm = numeric * 100.0
            unit = "m"
        else:
            if lowered_unit and lowered_unit not in {"cm", "centimeters"}:
                raise ValueError(f"Invalid unit '{inline_unit}' for height; expected cm.")
            cm = numeric
            unit = "cm"
        if not (20.0 <= cm <= 260.0):
            raise ValueError("height must fall within physiologic range (20 to 260 cm).")
        formatted = f"{numeric:.1f}".rstrip("0").rstrip(".")
        return VitalMeasurementValue(
            value=formatted,
            unit=unit,
            original_text=original_text,
            numeric_value=numeric,
        )

    raise ValueError(f"Unsupported vital sign field '{vital_key}'.")


class FieldConflictCandidate(BaseModel):
    """Conflicting value observed in conversation history without silent resolution."""

    value: Any
    source_message_sequences: list[int] = Field(default_factory=list)
    source_quote: str | None = None


class ExtractedFieldNode(BaseModel):
    """Single extracted field with value, conversation provenance, certainty, and review state."""

    value: Any | None = None
    source_message_sequences: list[int] = Field(default_factory=list)
    source_quote: str | None = None
    certainty: FieldCertainty | None = None
    verification_status: FieldVerificationStatus = FieldVerificationStatus.MISSING
    original_ai_value: Any | None = None
    conflicting_values: list[FieldConflictCandidate] = Field(default_factory=list)
    conflict_note: str | None = None


class PatientIdentificationSection(BaseModel):
    """Category A: Patient identification fields."""

    patient_full_name: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    patient_id: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    age: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    date_of_birth: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    sex: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    phone_number: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    address: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)


class ClinicalPresentationSection(BaseModel):
    """Category B: Clinical presentation fields."""

    chief_complaint: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    presenting_symptoms: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    symptom_duration: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    symptom_onset: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    relevant_medical_history: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    relevant_surgical_history: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    examination_findings: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    clinical_observations: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    working_diagnosis: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)


class VitalSignsSection(BaseModel):
    """Category C: Vital signs with validated measurements and units."""

    blood_pressure: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    heart_rate: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    respiratory_rate: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    temperature: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    oxygen_saturation: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    weight: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    height: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)


class InvestigationsTreatmentSection(BaseModel):
    """Category D: Investigations and treatments already undertaken."""

    laboratory_results: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    imaging_results: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    other_investigations: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    current_medications: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    known_allergies: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    treatment_already_provided: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)


class ReferralDetailsSection(BaseModel):
    """Category E: Referral routing and urgency context."""

    referral_reason: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    requested_specialty: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    requested_department: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    requested_service: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    referring_hospital_id: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    destination_hospital_id: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    urgency_level: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    relevant_clinical_context: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    referring_clinician: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    required_procedures: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)
    required_equipment: ExtractedFieldNode = Field(default_factory=ExtractedFieldNode)


class StructuredReferralData(BaseModel):
    """All structured referral categories stored safely in ReferralDraft."""

    patient_identification: PatientIdentificationSection = Field(
        default_factory=PatientIdentificationSection
    )
    clinical_presentation: ClinicalPresentationSection = Field(
        default_factory=ClinicalPresentationSection
    )
    vital_signs: VitalSignsSection = Field(default_factory=VitalSignsSection)
    investigations_and_treatment: InvestigationsTreatmentSection = Field(
        default_factory=InvestigationsTreatmentSection
    )
    referral_details: ReferralDetailsSection = Field(default_factory=ReferralDetailsSection)


FieldKind = Literal["string", "string_list", "vital", "urgency", "sex", "dob", "phone", "uuid"]


FIELD_REGISTRY: tuple[tuple[str, str, str, str, FieldKind, bool], ...] = (
    ("patient_identification.patient_full_name", "patient_identification", "patient_full_name", "Patient Full Name", "string", False),
    ("patient_identification.patient_id", "patient_identification", "patient_id", "Patient ID", "string", False),
    ("patient_identification.age", "patient_identification", "age", "Age", "string", True),
    ("patient_identification.date_of_birth", "patient_identification", "date_of_birth", "Date of Birth", "dob", False),
    ("patient_identification.sex", "patient_identification", "sex", "Sex", "sex", True),
    ("patient_identification.phone_number", "patient_identification", "phone_number", "Phone Number", "phone", False),
    ("patient_identification.address", "patient_identification", "address", "Address", "string", False),
    ("clinical_presentation.chief_complaint", "clinical_presentation", "chief_complaint", "Chief Complaint", "string", True),
    ("clinical_presentation.presenting_symptoms", "clinical_presentation", "presenting_symptoms", "Presenting Symptoms", "string_list", True),
    ("clinical_presentation.symptom_duration", "clinical_presentation", "symptom_duration", "Symptom Duration", "string", False),
    ("clinical_presentation.symptom_onset", "clinical_presentation", "symptom_onset", "Symptom Onset", "string", False),
    ("clinical_presentation.relevant_medical_history", "clinical_presentation", "relevant_medical_history", "Relevant Medical History", "string_list", False),
    ("clinical_presentation.relevant_surgical_history", "clinical_presentation", "relevant_surgical_history", "Relevant Surgical History", "string_list", False),
    ("clinical_presentation.examination_findings", "clinical_presentation", "examination_findings", "Examination Findings", "string", False),
    ("clinical_presentation.clinical_observations", "clinical_presentation", "clinical_observations", "Clinical Observations", "string", False),
    ("vital_signs.blood_pressure", "vital_signs", "blood_pressure", "Blood Pressure", "vital", False),
    ("vital_signs.heart_rate", "vital_signs", "heart_rate", "Heart Rate", "vital", False),
    ("vital_signs.respiratory_rate", "vital_signs", "respiratory_rate", "Respiratory Rate", "vital", False),
    ("vital_signs.temperature", "vital_signs", "temperature", "Temperature", "vital", False),
    ("vital_signs.oxygen_saturation", "vital_signs", "oxygen_saturation", "Oxygen Saturation (SpO2)", "vital", False),
    ("vital_signs.weight", "vital_signs", "weight", "Weight", "vital", False),
    ("vital_signs.height", "vital_signs", "height", "Height", "vital", False),
    ("investigations_and_treatment.laboratory_results", "investigations_and_treatment", "laboratory_results", "Laboratory Results", "string_list", False),
    ("investigations_and_treatment.imaging_results", "investigations_and_treatment", "imaging_results", "Imaging Results", "string_list", False),
    ("investigations_and_treatment.other_investigations", "investigations_and_treatment", "other_investigations", "Other Investigations", "string_list", False),
    ("investigations_and_treatment.current_medications", "investigations_and_treatment", "current_medications", "Current Medications", "string_list", False),
    ("investigations_and_treatment.known_allergies", "investigations_and_treatment", "known_allergies", "Known Allergies", "string_list", False),
    ("investigations_and_treatment.treatment_already_provided", "investigations_and_treatment", "treatment_already_provided", "Treatment Already Provided", "string", False),
    ("referral_details.referral_reason", "referral_details", "referral_reason", "Referral Reason", "string", True),
    ("referral_details.requested_specialty", "referral_details", "requested_specialty", "Requested Specialty", "string", True),
    ("referral_details.requested_department", "referral_details", "requested_department", "Requested Department", "string", False),
    ("referral_details.requested_service", "referral_details", "requested_service", "Requested Service", "string", False),
    ("referral_details.referring_hospital_id", "referral_details", "referring_hospital_id", "Referring Hospital", "uuid", True),
    ("referral_details.destination_hospital_id", "referral_details", "destination_hospital_id", "Explicit Destination Hospital", "uuid", False),
    ("referral_details.urgency_level", "referral_details", "urgency_level", "Urgency Level", "urgency", True),
    ("referral_details.relevant_clinical_context", "referral_details", "relevant_clinical_context", "Relevant Clinical Context", "string", False),
)

FIELD_META_BY_PATH: dict[str, tuple[str, str, str, FieldKind, bool]] = {
    path: (section, key, label, kind, core_required)
    for path, section, key, label, kind, core_required in FIELD_REGISTRY
}

OPTIONAL_EXTENSION_FIELD_META: dict[str, tuple[str, str, str, FieldKind, bool]] = {
    "clinical_presentation.working_diagnosis": (
        "clinical_presentation",
        "working_diagnosis",
        "Preliminary Diagnosis / Suspected Condition",
        "string",
        False,
    ),
    "referral_details.referring_clinician": (
        "referral_details",
        "referring_clinician",
        "Referring Clinician",
        "string",
        False,
    ),
    "referral_details.required_procedures": (
        "referral_details",
        "required_procedures",
        "Required Procedures / Treatment",
        "string_list",
        False,
    ),
    "referral_details.required_equipment": (
        "referral_details",
        "required_equipment",
        "Required Equipment / Capabilities",
        "string_list",
        False,
    ),
}

ALL_EDITABLE_FIELD_META: dict[str, tuple[str, str, str, FieldKind, bool]] = {
    **FIELD_META_BY_PATH,
    **OPTIONAL_EXTENSION_FIELD_META,
}


# ---------------------------------------------------------------------------
# Strict raw schemas used to constrain and validate LLM JSON output
# ---------------------------------------------------------------------------


class _RawConflictOption(BaseModel):
    value: Any
    source_message_sequences: list[int] = Field(default_factory=list)
    source_quote: str | None = Field(default=None, max_length=200)


class _RawFieldBase(BaseModel):
    source_message_sequences: list[int] = Field(default_factory=list)
    source_quote: str | None = Field(default=None, max_length=200)
    certainty: FieldCertainty | None = None
    needs_verification: bool = False
    is_conflicting: bool = False
    conflicts: list[_RawConflictOption] = Field(default_factory=list)
    conflict_note: str | None = Field(default=None, max_length=300)


class AIRawStringField(_RawFieldBase):
    value: str | None = Field(default=None, max_length=1200)


class AIRawListField(_RawFieldBase):
    value: list[str] | None = None


class AIRawVitalValue(BaseModel):
    value: str = Field(min_length=1, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
    original_text: str | None = Field(default=None, max_length=120)


class AIRawVitalField(_RawFieldBase):
    value: AIRawVitalValue | str | None = None


class AIRawUrgencyField(_RawFieldBase):
    value: UrgencyLevel | None = None


class AIRawPatientIdentification(BaseModel):
    patient_full_name: AIRawStringField = Field(default_factory=AIRawStringField)
    patient_id: AIRawStringField = Field(default_factory=AIRawStringField)
    age: AIRawStringField = Field(default_factory=AIRawStringField)
    date_of_birth: AIRawStringField = Field(default_factory=AIRawStringField)
    sex: AIRawStringField = Field(default_factory=AIRawStringField)
    phone_number: AIRawStringField = Field(default_factory=AIRawStringField)
    address: AIRawStringField = Field(default_factory=AIRawStringField)


class AIRawClinicalPresentation(BaseModel):
    chief_complaint: AIRawStringField = Field(default_factory=AIRawStringField)
    presenting_symptoms: AIRawListField = Field(default_factory=AIRawListField)
    symptom_duration: AIRawStringField = Field(default_factory=AIRawStringField)
    symptom_onset: AIRawStringField = Field(default_factory=AIRawStringField)
    relevant_medical_history: AIRawListField = Field(default_factory=AIRawListField)
    relevant_surgical_history: AIRawListField = Field(default_factory=AIRawListField)
    examination_findings: AIRawStringField = Field(default_factory=AIRawStringField)
    clinical_observations: AIRawStringField = Field(default_factory=AIRawStringField)


class AIRawVitalSigns(BaseModel):
    blood_pressure: AIRawVitalField = Field(default_factory=AIRawVitalField)
    heart_rate: AIRawVitalField = Field(default_factory=AIRawVitalField)
    respiratory_rate: AIRawVitalField = Field(default_factory=AIRawVitalField)
    temperature: AIRawVitalField = Field(default_factory=AIRawVitalField)
    oxygen_saturation: AIRawVitalField = Field(default_factory=AIRawVitalField)
    weight: AIRawVitalField = Field(default_factory=AIRawVitalField)
    height: AIRawVitalField = Field(default_factory=AIRawVitalField)


class AIRawInvestigationsTreatment(BaseModel):
    laboratory_results: AIRawListField = Field(default_factory=AIRawListField)
    imaging_results: AIRawListField = Field(default_factory=AIRawListField)
    other_investigations: AIRawListField = Field(default_factory=AIRawListField)
    current_medications: AIRawListField = Field(default_factory=AIRawListField)
    known_allergies: AIRawListField = Field(default_factory=AIRawListField)
    treatment_already_provided: AIRawStringField = Field(default_factory=AIRawStringField)


class AIRawReferralDetails(BaseModel):
    referral_reason: AIRawStringField = Field(default_factory=AIRawStringField)
    requested_specialty: AIRawStringField = Field(default_factory=AIRawStringField)
    requested_department: AIRawStringField = Field(default_factory=AIRawStringField)
    requested_service: AIRawStringField = Field(default_factory=AIRawStringField)
    destination_hospital_id: AIRawStringField = Field(default_factory=AIRawStringField)
    urgency_level: AIRawUrgencyField = Field(default_factory=AIRawUrgencyField)
    relevant_clinical_context: AIRawStringField = Field(default_factory=AIRawStringField)


class RawAIExtractionEnvelope(BaseModel):
    """Top-level schema validated on every AI extraction response."""

    patient_identification: AIRawPatientIdentification = Field(
        default_factory=AIRawPatientIdentification
    )
    clinical_presentation: AIRawClinicalPresentation = Field(
        default_factory=AIRawClinicalPresentation
    )
    vital_signs: AIRawVitalSigns = Field(default_factory=AIRawVitalSigns)
    investigations_and_treatment: AIRawInvestigationsTreatment = Field(
        default_factory=AIRawInvestigationsTreatment
    )
    referral_details: AIRawReferralDetails = Field(default_factory=AIRawReferralDetails)


# ---------------------------------------------------------------------------
# API Response & Draft Mutation Contracts
# ---------------------------------------------------------------------------


class FieldConflictRecord(BaseModel):
    """Structured conflict entry asking the liaison to resolve discrepancies."""

    field_path: str
    field_label: str
    candidates: list[FieldConflictCandidate]
    prompt_for_liaison: str
    resolved: bool = False


class ExtractionSummaryCounts(BaseModel):
    """Deterministic field counts (never misleading accuracy percentages)."""

    extracted_fields_count: int
    missing_fields_count: int
    needs_verification_count: int
    conflicting_fields_count: int
    human_verified_count: int
    human_corrected_count: int


class FieldPatchItem(BaseModel):
    """Explicit human edit or verification update targeting a single field path."""

    path: str
    value: Any | None = None
    mark_verified: bool = True
    resolve_conflict: bool = False

    @field_validator("path")
    @classmethod
    def validate_field_path(cls, value: str) -> str:
        """Restrict updates strictly to canonical editable extraction paths."""
        if value not in ALL_EDITABLE_FIELD_META:
            raise ValueError(f"Unknown referral draft field path '{value}'.")
        if value == "referral_details.referring_hospital_id":
            raise ValueError("referring_hospital_id is derived from your authorized hospital scope.")
        return value


class ReferralDraftPatchRequest(BaseModel):
    """Human review/correction update payload for an existing ReferralDraft."""

    updates: list[FieldPatchItem] = Field(min_length=1, max_length=40)


class ReferralDraftSummaryResponse(BaseModel):
    """Paginated summary view of a Referring Liaison's referral draft."""

    id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    referring_hospital_id: uuid.UUID
    referring_hospital: HospitalSummary | None = None
    destination_hospital_id: uuid.UUID | None = None
    created_by_user_id: uuid.UUID
    extraction_status: DraftExtractionStatus
    urgency_level: UrgencyLevel | None = None
    required_specialty_name: str | None = None
    chief_complaint: str | None = None
    patient_age_group_or_age: str | None = None
    patient_sex: str | None = None
    extracted_fields_count: int = 0
    missing_fields_count: int = 0
    needs_verification_count: int = 0
    conflicting_fields_count: int = 0
    is_validated: bool = False
    last_extracted_at: datetime | None = None
    last_extracted_model: str | None = None
    created_at: datetime
    updated_at: datetime


class ReferralDraftListResponse(BaseModel):
    """Paginated list of authorized ReferralDraft records."""

    items: list[ReferralDraftSummaryResponse]
    total: int
    limit: int
    offset: int
    has_more: bool
    selected_hospital: HospitalSummary
    active_assignments: list[LiaisonAssignmentResponse]


class ReferralDraftDetailResponse(BaseModel):
    """Full structured ReferralDraft detail with provenance, conflicts, and safety metadata."""

    id: uuid.UUID
    conversation_id: uuid.UUID | None = None
    referring_hospital_id: uuid.UUID
    referring_hospital: HospitalSummary | None = None
    destination_hospital_id: uuid.UUID | None = None
    created_by_user_id: uuid.UUID
    required_specialty_id: uuid.UUID | None = None
    required_specialty_name: str | None = None
    extraction_status: DraftExtractionStatus
    structured_data: StructuredReferralData
    original_extracted_data: StructuredReferralData | dict[str, Any]
    missing_fields: list[str]
    conflicting_fields: list[FieldConflictRecord]
    fields_requiring_verification: list[str]
    validation_errors: list[str]
    follow_up_questions: list[str]
    summary: ExtractionSummaryCounts
    preserved_human_fields: list[str] = Field(default_factory=list)
    is_validated: bool
    validated_at: datetime | None = None
    last_extracted_at: datetime | None = None
    last_extracted_model: str | None = None
    created_at: datetime
    updated_at: datetime
    advisory_notice: str = (
        "Administrative and informational assistance only. AI extraction does not diagnose, "
        "prescribe, validate clinical eligibility, or approve/submit referrals."
    )
