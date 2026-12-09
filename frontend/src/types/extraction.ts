import type { HospitalSummary, LiaisonAssignment } from './auth';

export type FieldCertainty = 'HIGH' | 'MEDIUM' | 'LOW' | 'UNCERTAIN';

export type FieldVerificationStatus =
  | 'AI_EXTRACTED'
  | 'MISSING'
  | 'NEEDS_VERIFICATION'
  | 'CONFLICTING'
  | 'HUMAN_VERIFIED'
  | 'HUMAN_CORRECTED';

export type DraftExtractionStatus =
  | 'PENDING'
  | 'EXTRACTED'
  | 'NEEDS_VERIFICATION'
  | 'HAS_CONFLICTS'
  | 'HUMAN_VERIFIED';

export type UrgencyTier = 'ROUTINE' | 'URGENT' | 'EMERGENCY' | 'CRITICAL';

export interface VitalMeasurementValue {
  value: string;
  unit: string;
  original_text: string;
  numeric_value?: number | null;
  systolic?: number | null;
  diastolic?: number | null;
}

export interface FieldConflictCandidate {
  value: unknown;
  source_message_sequences: number[];
  source_quote: string | null;
}

export interface ExtractedFieldNode {
  value: string | string[] | VitalMeasurementValue | null;
  source_message_sequences: number[];
  source_quote: string | null;
  certainty: FieldCertainty | null;
  verification_status: FieldVerificationStatus;
  original_ai_value: unknown;
  conflicting_values: FieldConflictCandidate[];
  conflict_note: string | null;
}

export interface StructuredReferralData {
  patient_identification: {
    patient_full_name: ExtractedFieldNode;
    patient_id: ExtractedFieldNode;
    age: ExtractedFieldNode;
    date_of_birth: ExtractedFieldNode;
    sex: ExtractedFieldNode;
    phone_number: ExtractedFieldNode;
    address: ExtractedFieldNode;
  };
  clinical_presentation: {
    chief_complaint: ExtractedFieldNode;
    presenting_symptoms: ExtractedFieldNode;
    symptom_duration: ExtractedFieldNode;
    symptom_onset: ExtractedFieldNode;
    relevant_medical_history: ExtractedFieldNode;
    relevant_surgical_history: ExtractedFieldNode;
    examination_findings: ExtractedFieldNode;
    clinical_observations: ExtractedFieldNode;
    working_diagnosis?: ExtractedFieldNode;
  };
  vital_signs: {
    blood_pressure: ExtractedFieldNode;
    heart_rate: ExtractedFieldNode;
    respiratory_rate: ExtractedFieldNode;
    temperature: ExtractedFieldNode;
    oxygen_saturation: ExtractedFieldNode;
    weight: ExtractedFieldNode;
    height: ExtractedFieldNode;
  };
  investigations_and_treatment: {
    laboratory_results: ExtractedFieldNode;
    imaging_results: ExtractedFieldNode;
    other_investigations: ExtractedFieldNode;
    current_medications: ExtractedFieldNode;
    known_allergies: ExtractedFieldNode;
    treatment_already_provided: ExtractedFieldNode;
  };
  referral_details: {
    referral_reason: ExtractedFieldNode;
    requested_specialty: ExtractedFieldNode;
    requested_department: ExtractedFieldNode;
    requested_service: ExtractedFieldNode;
    referring_hospital_id: ExtractedFieldNode;
    destination_hospital_id: ExtractedFieldNode;
    urgency_level: ExtractedFieldNode;
    relevant_clinical_context: ExtractedFieldNode;
    referring_clinician?: ExtractedFieldNode;
    required_procedures?: ExtractedFieldNode;
    required_equipment?: ExtractedFieldNode;
  };
}

export interface FieldConflictRecord {
  field_path: string;
  field_label: string;
  candidates: FieldConflictCandidate[];
  prompt_for_liaison: string;
  resolved: boolean;
}

export interface ExtractionSummaryCounts {
  extracted_fields_count: number;
  missing_fields_count: number;
  needs_verification_count: number;
  conflicting_fields_count: number;
  human_verified_count: number;
  human_corrected_count: number;
}

export interface ReferralDraftSummary {
  id: string;
  conversation_id: string | null;
  referring_hospital_id: string;
  referring_hospital: HospitalSummary | null;
  destination_hospital_id: string | null;
  created_by_user_id: string;
  extraction_status: DraftExtractionStatus;
  urgency_level: UrgencyTier | null;
  required_specialty_name: string | null;
  chief_complaint: string | null;
  patient_age_group_or_age: string | null;
  patient_sex: string | null;
  extracted_fields_count: number;
  missing_fields_count: number;
  needs_verification_count: number;
  conflicting_fields_count: number;
  is_validated: boolean;
  last_extracted_at: string | null;
  last_extracted_model: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReferralDraftListResponse {
  items: ReferralDraftSummary[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  selected_hospital: HospitalSummary;
  active_assignments: LiaisonAssignment[];
}

export interface ReferralDraftDetail {
  id: string;
  conversation_id: string | null;
  referring_hospital_id: string;
  referring_hospital: HospitalSummary | null;
  destination_hospital_id: string | null;
  created_by_user_id: string;
  required_specialty_id: string | null;
  required_specialty_name: string | null;
  extraction_status: DraftExtractionStatus;
  structured_data: StructuredReferralData;
  original_extracted_data: StructuredReferralData | Record<string, unknown>;
  missing_fields: string[];
  conflicting_fields: FieldConflictRecord[];
  fields_requiring_verification: string[];
  validation_errors: string[];
  follow_up_questions: string[];
  summary: ExtractionSummaryCounts;
  preserved_human_fields: string[];
  is_validated: boolean;
  validated_at: string | null;
  last_extracted_at: string | null;
  last_extracted_model: string | null;
  created_at: string;
  updated_at: string;
  advisory_notice: string;
}

export interface FieldPatchItem {
  path: string;
  value?: unknown;
  mark_verified?: boolean;
  resolve_conflict?: boolean;
}
