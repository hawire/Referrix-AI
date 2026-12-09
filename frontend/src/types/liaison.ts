import type { HospitalSummary, LiaisonAssignment, UserProfile } from './auth';

export type ReferralStatus =
  | 'CONVERSATION_STARTED'
  | 'INFORMATION_COLLECTION'
  | 'INFORMATION_VALIDATION'
  | 'REFERRAL_DRAFT'
  | 'DOCUMENT_GENERATION'
  | 'DOCUMENT_PREVIEW'
  | 'HOSPITAL_MATCHING'
  | 'LIAISON_CONFIRMATION'
  | 'REFERRAL_SUBMITTED'
  | 'RECEIVING_HOSPITAL_REVIEW'
  | 'ACCEPTED'
  | 'REJECTED'
  | 'ADDITIONAL_INFO_REQUESTED'
  | 'ALTERNATIVE_COORDINATION'
  | 'APPOINTMENT_CONFIRMED'
  | 'TRANSFER_COORDINATED'
  | 'HANDOVER'
  | 'COMPLETED'
  | 'CANCELLED';

export type UrgencyLevel = 'ROUTINE' | 'URGENT' | 'EMERGENCY' | 'CRITICAL';

export interface ReferralStatusCount {
  status: ReferralStatus;
  label: string;
  count: number;
}

export interface ReferralActivityItem {
  id: string;
  referral_code: string;
  status: ReferralStatus;
  urgency_level: UrgencyLevel;
  counterpart_hospital: HospitalSummary | null;
  required_specialty_name: string | null;
  submitted_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
  is_demo_data: boolean;
}

export interface ReferringDashboardStats {
  total_referrals: number;
  pending_referrals: number;
  accepted_referrals: number;
  rejected_referrals: number;
  completed_referrals: number;
  cancelled_referrals: number;
}

export interface ReceivingDashboardStats {
  total_incoming_referrals: number;
  pending_incoming_referrals: number;
  accepted_referrals: number;
  rejected_referrals: number;
  completed_referrals: number;
  cancelled_referrals: number;
}

export interface ReferringDashboardResponse {
  dashboard_role: 'REFERRING';
  liaison: UserProfile;
  selected_hospital: HospitalSummary;
  active_assignments: LiaisonAssignment[];
  stats: ReferringDashboardStats;
  status_distribution: ReferralStatusCount[];
  recent_activity: ReferralActivityItem[];
  referral_data_available: boolean;
  availability_notice: string | null;
}

export interface ReceivingDashboardResponse {
  dashboard_role: 'RECEIVING';
  liaison: UserProfile;
  selected_hospital: HospitalSummary;
  active_assignments: LiaisonAssignment[];
  stats: ReceivingDashboardStats;
  status_distribution: ReferralStatusCount[];
  recent_activity: ReferralActivityItem[];
  referral_data_available: boolean;
  availability_notice: string | null;
}
