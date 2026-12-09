import { apiClient } from './client';
import type {
  DraftExtractionStatus,
  FieldPatchItem,
  ReferralDraftDetail,
  ReferralDraftListResponse,
  UrgencyTier,
} from '../types/extraction';

export interface ListReferralDraftsParams {
  hospital_id?: string;
  conversation_id?: string;
  extraction_status?: DraftExtractionStatus;
  urgency_level?: UrgencyTier;
  has_conflicts?: boolean;
  is_validated?: boolean;
  limit?: number;
  offset?: number;
}

export async function extractConversationReferral(
  conversationId: string
): Promise<ReferralDraftDetail> {
  const response = await apiClient.post<ReferralDraftDetail>(
    `/api/v1/ai/conversations/${conversationId}/extract`,
    undefined,
    { timeout: 35000 }
  );
  return response.data;
}

export async function fetchReferralDrafts(
  params?: ListReferralDraftsParams
): Promise<ReferralDraftListResponse> {
  const response = await apiClient.get<ReferralDraftListResponse>('/api/v1/ai/referral-drafts', {
    params,
  });
  return response.data;
}

export async function fetchReferralDraftDetail(draftId: string): Promise<ReferralDraftDetail> {
  const response = await apiClient.get<ReferralDraftDetail>(
    `/api/v1/ai/referral-drafts/${draftId}`
  );
  return response.data;
}

export async function updateReferralDraft(
  draftId: string,
  updates: FieldPatchItem[]
): Promise<ReferralDraftDetail> {
  const response = await apiClient.patch<ReferralDraftDetail>(
    `/api/v1/ai/referral-drafts/${draftId}`,
    { updates }
  );
  return response.data;
}

export async function reextractReferralDraft(draftId: string): Promise<ReferralDraftDetail> {
  const response = await apiClient.post<ReferralDraftDetail>(
    `/api/v1/ai/referral-drafts/${draftId}/reextract`,
    undefined,
    { timeout: 35000 }
  );
  return response.data;
}
