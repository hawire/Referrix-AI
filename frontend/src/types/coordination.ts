import type { HospitalSummary, LiaisonAssignment } from './auth';
import type { StructuredReferralData } from './extraction';
import type { ReferralStatus } from './liaison';

export type ResourceType =
  | 'BED'
  | 'ICU_BED'
  | 'NICU_BED'
  | 'EQUIPMENT'
  | 'DIAGNOSTIC'
  | 'SERVICE'
  | 'BLOOD_BANK'
  | 'OPERATING_THEATER'
  | 'OTHER';

export type ResourceAvailabilityStatus =
  | 'UNKNOWN'
  | 'AVAILABLE'
  | 'LIMITED'
  | 'UNAVAILABLE'
  | 'MAINTENANCE';

export type VerificationStatus = 'UNVERIFIED' | 'DEMO_ONLY' | 'VERIFIED' | 'STALE';

export type UrgencyLevel = 'ROUTINE' | 'URGENT' | 'EMERGENCY' | 'CRITICAL';

export type ReferralDecision =
  | 'ACCEPTED'
  | 'REJECTED'
  | 'ADDITIONAL_INFO_REQUESTED'
  | 'INFO_PROVIDED'
  | 'NOTE';

export type AppointmentStatus = 'SCHEDULED' | 'CONFIRMED' | 'RESCHEDULED' | 'COMPLETED' | 'CANCELLED';

export type TransferStatus =
  | 'PLANNED'
  | 'DISPATCHED'
  | 'IN_TRANSIT'
  | 'ARRIVED'
  | 'HANDOVER_COMPLETE'
  | 'CANCELLED';

export interface ReferralDocumentSummary {
  id: string;
  referral_id: string | null;
  draft_id: string | null;
  version: number;
  source_draft_version: number | null;
  document_type: string;
  title: string;
  content_format: string;
  checksum_sha256: string | null;
  file_size_bytes: number | null;
  generated_by_user_id: string | null;
  generated_by_name: string | null;
  is_current: boolean;
  is_outdated: boolean;
  outdated_reason: string | null;
  reference_number: string;
  created_at: string;
  updated_at: string;
}

export interface ReferralDocumentList {
  items: ReferralDocumentSummary[];
  total: number;
  current_draft_version: number | null;
  has_current_document: boolean;
  is_current_outdated: boolean;
}

export interface HospitalResourceItem {
  id: string;
  hospital_id: string;
  department_id: string | null;
  department_name: string | null;
  specialty_id: string | null;
  specialty_name: string | null;
  resource_type: ResourceType;
  name: string;
  code: string | null;
  total_capacity: number | null;
  available_capacity: number | null;
  unit: string | null;
  availability_status: ResourceAvailabilityStatus;
  verification_status: VerificationStatus;
  is_verified: boolean;
  is_stale: boolean;
  is_demo_data: boolean;
  verified_by_user_id: string | null;
  verified_by_name: string | null;
  verified_at: string | null;
  verification_notes: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MatchingFactorBreakdown {
  specialty_department_score: number;
  verified_resource_score: number;
  capability_urgency_score: number;
  geographic_suitability_score: number;
  total_score: number;
}

export interface HospitalMatchCandidate {
  hospital: HospitalSummary;
  availability_tier: 'RECOMMENDED_VERIFIED' | 'LIMITED_CAPACITY' | 'UNVERIFIED_CAPACITY' | 'UNSUITABLE';
  match_score: number;
  factor_breakdown: MatchingFactorBreakdown;
  matching_specialties: string[];
  matching_departments: string[];
  verified_resources: HospitalResourceItem[];
  unknown_or_unverified_resources: HospitalResourceItem[];
  last_resource_updated_at: string | null;
  match_reasons: string[];
  warnings: string[];
  missing_information: string[];
}

export interface HospitalMatchResponse {
  scoring_methodology: Record<string, number>;
  required_specialty_name: string | null;
  urgency_level: UrgencyLevel | null;
  referring_hospital: HospitalSummary | null;
  candidates: HospitalMatchCandidate[];
  total_evaluated: number;
}

export interface DestinationAttemptItem {
  id: string;
  referral_id: string;
  receiving_hospital_id: string;
  receiving_hospital_name: string;
  receiving_hospital_code: string;
  attempt_number: number;
  status: string;
  match_score: number | null;
  match_rationale: Record<string, unknown> | null;
  change_reason: string | null;
  is_active_attempt: boolean;
  submitted_at: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface ReferralDecisionItem {
  id: string;
  referral_id: string;
  destination_attempt_id: string | null;
  hospital_id: string;
  hospital_code: string;
  hospital_name: string;
  responder_user_id: string;
  responder_name: string;
  decision: ReferralDecision;
  reason: string | null;
  requested_information: Record<string, unknown> | null;
  verified_resources_snapshot: Record<string, unknown> | null;
  responded_at: string;
}

export interface AppointmentItem {
  id: string;
  referral_id: string;
  hospital_id: string;
  hospital_name: string;
  hospital_code: string;
  department_id: string | null;
  department_name: string | null;
  confirmed_by_user_id: string | null;
  confirmed_by_name: string | null;
  scheduled_start: string;
  scheduled_end: string | null;
  location_details: string | null;
  attending_clinician: string | null;
  status: AppointmentStatus;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface TransferItem {
  id: string;
  referral_id: string;
  from_hospital_id: string;
  from_hospital_code: string;
  from_hospital_name: string;
  to_hospital_id: string;
  to_hospital_code: string;
  to_hospital_name: string;
  coordinated_by_user_id: string | null;
  coordinated_by_name: string | null;
  handover_received_by_user_id: string | null;
  handover_received_by_name: string | null;
  transport_mode: string | null;
  escort_details: string | null;
  status: TransferStatus;
  departed_at: string | null;
  arrived_at: string | null;
  handover_completed_at: string | null;
  handover_notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReferralTimelineEvent {
  id: string;
  action: string;
  outcome: string;
  actor_name: string | null;
  hospital_code: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface ReferralSummaryItem {
  id: string;
  referral_code: string;
  draft_id: string | null;
  referring_hospital: HospitalSummary;
  current_receiving_hospital: HospitalSummary | null;
  required_specialty_id: string | null;
  required_specialty_name: string | null;
  status: ReferralStatus;
  urgency_level: UrgencyLevel;
  patient_synthetic_ref: string;
  clinical_summary: string;
  submitted_at: string | null;
  completed_at: string | null;
  created_by_user_id: string;
  created_by_name: string | null;
  attempts_count: number;
  documents_count: number;
  updated_at: string;
  created_at: string;
}

export interface ReferralListResponse {
  items: ReferralSummaryItem[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  selected_hospital: HospitalSummary;
  active_assignments: LiaisonAssignment[];
  role_scope: 'REFERRING' | 'RECEIVING';
}

export interface ReferralDetail {
  id: string;
  referral_code: string;
  draft_id: string | null;
  conversation_id: string | null;
  referring_hospital: HospitalSummary;
  current_receiving_hospital: HospitalSummary | null;
  required_specialty_id: string | null;
  required_specialty_name: string | null;
  status: ReferralStatus;
  urgency_level: UrgencyLevel;
  patient_synthetic_ref: string;
  clinical_summary: string;
  submitted_at: string | null;
  completed_at: string | null;
  created_by_user_id: string;
  created_by_name: string | null;
  structured_data: StructuredReferralData | null;
  documents: ReferralDocumentSummary[];
  destination_attempts: DestinationAttemptItem[];
  responses: ReferralDecisionItem[];
  appointments: AppointmentItem[];
  transfers: TransferItem[];
  timeline: ReferralTimelineEvent[];
  allowed_next_actions: string[];
  created_at: string;
  updated_at: string;
}

export interface AlternativeMatchResponse {
  referral_id: string;
  referral_code: string;
  current_status: string;
  prior_attempts_count: number;
  excluded_hospital_ids: string[];
  reason_for_alternative: string;
  matching: HospitalMatchResponse;
}

export interface NotificationDeliveryChannelStatus {
  channel: string;
  configured: boolean;
  delivered: boolean;
  status: string;
  detail: string;
}

export interface NotificationItem {
  id: string;
  recipient_user_id: string | null;
  hospital_id: string | null;
  hospital_code: string | null;
  referral_id: string | null;
  notification_type: string;
  title: string;
  message: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface NotificationListResponse {
  items: NotificationItem[];
  total: number;
  unread_count: number;
  channels: NotificationDeliveryChannelStatus[];
}

export interface ScopedDepartmentItem {
  id: string;
  hospital_id: string;
  specialty_id: string | null;
  name: string;
  code: string | null;
  is_active: boolean;
}
