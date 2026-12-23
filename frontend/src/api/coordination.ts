import { apiClient } from './client';
import type { HospitalSummary } from '../types/auth';
import type {
  AlternativeMatchResponse,
  AppointmentItem,
  AppointmentStatus,
  HospitalMatchResponse,
  HospitalResourceItem,
  NotificationItem,
  NotificationListResponse,
  ReferralDecision,
  ReferralDetail,
  ReferralDocumentList,
  ReferralDocumentSummary,
  ReferralListResponse,
  ResourceAvailabilityStatus,
  ResourceType,
  ScopedDepartmentItem,
  TransferItem,
  TransferStatus,
  UrgencyLevel,
} from '../types/coordination';

export async function generateDraftDocument(
  draftId: string,
  title?: string
): Promise<ReferralDocumentSummary> {
  const { data } = await apiClient.post<ReferralDocumentSummary>(
    `/api/v1/referrals/drafts/${draftId}/documents`,
    title ? { title } : {}
  );
  return data;
}

export async function listDraftDocuments(draftId: string): Promise<ReferralDocumentList> {
  const { data } = await apiClient.get<ReferralDocumentList>(
    `/api/v1/referrals/drafts/${draftId}/documents`
  );
  return data;
}

export async function downloadDocumentBlob(documentId: string, inline = false): Promise<Blob> {
  const { data } = await apiClient.get<Blob>(
    `/api/v1/referrals/documents/${documentId}/download`,
    {
      params: inline ? { inline: true } : undefined,
      responseType: 'blob',
    }
  );
  return data;
}

export async function listHospitalResources(
  hospitalId: string,
  includeInactive = false
): Promise<HospitalResourceItem[]> {
  const { data } = await apiClient.get<HospitalResourceItem[]>(
    `/api/v1/hospitals/${hospitalId}/resources`,
    { params: includeInactive ? { include_inactive: true } : undefined }
  );
  return data;
}

export async function listScopedHospitalDepartments(
  hospitalId: string
): Promise<ScopedDepartmentItem[]> {
  const { data } = await apiClient.get<ScopedDepartmentItem[]>(
    `/api/v1/hospitals/${hospitalId}/departments`
  );
  return data;
}

export async function createHospitalResource(
  hospitalId: string,
  payload: {
    department_id?: string | null;
    specialty_id?: string | null;
    resource_type: ResourceType;
    name: string;
    total_capacity?: number | null;
    available_capacity?: number | null;
    unit?: string | null;
    availability_status: ResourceAvailabilityStatus;
    verify_now: boolean;
    verification_notes?: string | null;
  }
): Promise<HospitalResourceItem> {
  const { data } = await apiClient.post<HospitalResourceItem>(
    `/api/v1/hospitals/${hospitalId}/resources`,
    payload
  );
  return data;
}

export async function updateHospitalResource(
  hospitalId: string,
  resourceId: string,
  payload: {
    available_capacity?: number | null;
    total_capacity?: number | null;
    availability_status?: ResourceAvailabilityStatus;
    verify_now?: boolean;
    verification_notes?: string | null;
    is_active?: boolean;
  }
): Promise<HospitalResourceItem> {
  const { data } = await apiClient.patch<HospitalResourceItem>(
    `/api/v1/hospitals/${hospitalId}/resources/${resourceId}`,
    payload
  );
  return data;
}

export async function matchHospitalsForReferral(payload: {
  draft_id?: string;
  referring_hospital_id?: string;
  required_specialty_id?: string;
  required_specialty_name?: string;
  urgency_level?: UrgencyLevel;
  include_unsuitable?: boolean;
}): Promise<HospitalMatchResponse> {
  const { data } = await apiClient.post<HospitalMatchResponse>('/api/v1/matching/hospitals', payload);
  return data;
}

export async function selectDraftDestination(
  draftId: string,
  destinationHospitalId: string,
  selectionNotes?: string
): Promise<HospitalSummary> {
  const { data } = await apiClient.post<HospitalSummary>(
    `/api/v1/referrals/drafts/${draftId}/select-destination`,
    {
      destination_hospital_id: destinationHospitalId,
      selection_notes: selectionNotes ?? null,
    }
  );
  return data;
}

export async function submitReferral(payload: {
  draft_id: string;
  destination_hospital_id: string;
  confirm_information: boolean;
  match_score?: number;
  match_rationale?: Record<string, unknown>;
  submission_notes?: string;
}): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>('/api/v1/referrals/submit', payload);
  return data;
}

export async function listReferrals(params?: {
  hospital_id?: string;
  scope?: 'REFERRING' | 'RECEIVING';
  status?: string;
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<ReferralListResponse> {
  const { data } = await apiClient.get<ReferralListResponse>('/api/v1/referrals', { params });
  return data;
}

export async function getReferralDetail(referralId: string): Promise<ReferralDetail> {
  const { data } = await apiClient.get<ReferralDetail>(`/api/v1/referrals/${referralId}`);
  return data;
}

export async function markReferralUnderReview(referralId: string): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>(
    `/api/v1/referrals/${referralId}/mark-under-review`
  );
  return data;
}

export async function recordReceivingDecision(
  referralId: string,
  payload: {
    decision: ReferralDecision;
    reason?: string;
    requested_information?: Record<string, unknown>;
  }
): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>(
    `/api/v1/referrals/${referralId}/decision`,
    payload
  );
  return data;
}

export async function provideReferralInfo(
  referralId: string,
  responseNote: string
): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>(
    `/api/v1/referrals/${referralId}/provide-info`,
    { response_note: responseNote }
  );
  return data;
}

export async function getAlternativeCandidates(
  referralId: string
): Promise<AlternativeMatchResponse> {
  const { data } = await apiClient.get<AlternativeMatchResponse>(
    `/api/v1/referrals/${referralId}/alternative-candidates`
  );
  return data;
}

export async function rerouteReferral(
  referralId: string,
  payload: {
    new_destination_hospital_id: string;
    change_reason: string;
    confirm_reroute: boolean;
    match_score?: number;
    match_rationale?: Record<string, unknown>;
  }
): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>(
    `/api/v1/referrals/${referralId}/reroute`,
    payload
  );
  return data;
}

export async function cancelReferral(
  referralId: string,
  reason: string
): Promise<ReferralDetail> {
  const { data } = await apiClient.post<ReferralDetail>(`/api/v1/referrals/${referralId}/cancel`, {
    reason,
  });
  return data;
}

export async function createReferralAppointment(
  referralId: string,
  payload: {
    department_id?: string | null;
    scheduled_start: string;
    scheduled_end?: string | null;
    location_details?: string | null;
    attending_clinician?: string | null;
    confirm_immediately: boolean;
    notes?: string | null;
  }
): Promise<AppointmentItem> {
  const { data } = await apiClient.post<AppointmentItem>(
    `/api/v1/referrals/${referralId}/appointments`,
    payload
  );
  return data;
}

export async function updateReferralAppointment(
  referralId: string,
  appointmentId: string,
  payload: {
    status?: AppointmentStatus;
    location_details?: string | null;
    attending_clinician?: string | null;
    notes?: string | null;
  }
): Promise<AppointmentItem> {
  const { data } = await apiClient.patch<AppointmentItem>(
    `/api/v1/referrals/${referralId}/appointments/${appointmentId}`,
    payload
  );
  return data;
}

export async function createReferralTransfer(
  referralId: string,
  payload: {
    transport_mode: string;
    escort_details?: string | null;
    handover_notes?: string | null;
  }
): Promise<TransferItem> {
  const { data } = await apiClient.post<TransferItem>(
    `/api/v1/referrals/${referralId}/transfers`,
    payload
  );
  return data;
}

export async function updateReferralTransfer(
  referralId: string,
  transferId: string,
  payload: {
    status: TransferStatus;
    handover_notes?: string | null;
  }
): Promise<TransferItem> {
  const { data } = await apiClient.patch<TransferItem>(
    `/api/v1/referrals/${referralId}/transfers/${transferId}`,
    payload
  );
  return data;
}

export async function listNotifications(
  unreadOnly = false
): Promise<NotificationListResponse> {
  const { data } = await apiClient.get<NotificationListResponse>('/api/v1/notifications', {
    params: unreadOnly ? { unread_only: true } : undefined,
  });
  return data;
}

export async function markNotificationRead(notificationId: string): Promise<NotificationItem> {
  const { data } = await apiClient.patch<NotificationItem>(
    `/api/v1/notifications/${notificationId}/read`
  );
  return data;
}

export async function markAllNotificationsRead(): Promise<{ updated_count: number }> {
  const { data } = await apiClient.post<{ updated_count: number }>('/api/v1/notifications/read-all');
  return data;
}
