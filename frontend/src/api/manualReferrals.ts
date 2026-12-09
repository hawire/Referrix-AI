import { apiClient } from './client';
import type { HospitalMatchResponse } from '../types/coordination';
import type { ReferralDraftDetail, UrgencyTier } from '../types/extraction';

export interface ReferralSpecialtyOption {
  id: string;
  code: string;
  name: string;
  category: string | null;
  is_active: boolean;
}

export interface ManualReferralDraftPayload {
  hospital_id?: string | null;
  patient_full_name?: string | null;
  patient_id?: string | null;
  age?: string | null;
  date_of_birth?: string | null;
  sex?: string | null;
  phone_number?: string | null;
  address?: string | null;
  chief_complaint?: string | null;
  presenting_symptoms?: string[] | null;
  symptom_duration?: string | null;
  symptom_onset?: string | null;
  relevant_medical_history?: string[] | null;
  relevant_surgical_history?: string[] | null;
  examination_findings?: string | null;
  clinical_observations?: string | null;
  working_diagnosis?: string | null;
  blood_pressure?: string | null;
  heart_rate?: string | null;
  respiratory_rate?: string | null;
  temperature?: string | null;
  oxygen_saturation?: string | null;
  weight?: string | null;
  height?: string | null;
  laboratory_results?: string[] | null;
  imaging_results?: string[] | null;
  other_investigations?: string[] | null;
  current_medications?: string[] | null;
  known_allergies?: string[] | null;
  treatment_already_provided?: string | null;
  referring_clinician?: string | null;
  referral_reason?: string | null;
  requested_specialty?: string | null;
  requested_department?: string | null;
  requested_service?: string | null;
  required_procedures?: string[] | null;
  required_equipment?: string[] | null;
  urgency_level?: UrgencyTier | null;
  relevant_clinical_context?: string | null;
  destination_hospital_id?: string | null;
}

export interface DocumentExtractionUploadPayload {
  filename: string;
  mime_type?: string | null;
  content_base64: string;
  draft_id?: string | null;
  hospital_id?: string | null;
}

export interface DocumentExtractionResult {
  draft: ReferralDraftDetail;
  filename: string;
  extracted_summary: string;
  missing_fields: string[];
  clarification_questions: string[];
  recommended_hospitals: HospitalMatchResponse | null;
  ai_provider_used: string;
  ai_model_used: string;
  advisory_notice: string;
}

export async function fetchActiveReferralSpecialties(): Promise<ReferralSpecialtyOption[]> {
  const response = await apiClient.get<ReferralSpecialtyOption[]>('/api/v1/referrals/specialties');
  return response.data;
}

export async function createManualReferralDraft(
  payload: ManualReferralDraftPayload
): Promise<ReferralDraftDetail> {
  const response = await apiClient.post<ReferralDraftDetail>(
    '/api/v1/referrals/manual-drafts',
    payload
  );
  return response.data;
}

export async function updateManualReferralDraft(
  draftId: string,
  payload: ManualReferralDraftPayload
): Promise<ReferralDraftDetail> {
  const response = await apiClient.patch<ReferralDraftDetail>(
    `/api/v1/referrals/manual-drafts/${draftId}`,
    payload
  );
  return response.data;
}

export async function extractDocumentIntoReferralDraft(
  payload: DocumentExtractionUploadPayload
): Promise<DocumentExtractionResult> {
  const response = await apiClient.post<DocumentExtractionResult>(
    '/api/v1/referrals/extract-document',
    payload,
    { timeout: 45000 }
  );
  return response.data;
}
