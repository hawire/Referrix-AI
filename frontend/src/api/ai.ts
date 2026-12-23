import { apiClient } from './client';
import type {
  AIProviderStatus,
  ConversationDetailResponse,
  ConversationListResponse,
  ConversationStatus,
  ConversationSummary,
  SendMessageResponse,
} from '../types/ai';

export interface ListConversationsParams {
  hospital_id?: string;
  status?: ConversationStatus;
  include_archived?: boolean;
  limit?: number;
  offset?: number;
}

export interface PaginationParams {
  limit?: number;
  offset?: number;
}

export async function fetchAiStatus(): Promise<AIProviderStatus> {
  const response = await apiClient.get<AIProviderStatus>('/api/v1/ai/status');
  return response.data;
}

export async function fetchConversations(
  params?: ListConversationsParams
): Promise<ConversationListResponse> {
  const response = await apiClient.get<ConversationListResponse>('/api/v1/ai/conversations', {
    params,
  });
  return response.data;
}

export async function createConversation(payload: {
  hospital_id?: string;
  title?: string;
}): Promise<ConversationSummary> {
  const response = await apiClient.post<ConversationSummary>('/api/v1/ai/conversations', payload);
  return response.data;
}

export async function fetchConversationDetail(
  conversationId: string,
  params?: PaginationParams
): Promise<ConversationDetailResponse> {
  const response = await apiClient.get<ConversationDetailResponse>(
    `/api/v1/ai/conversations/${conversationId}`,
    { params }
  );
  return response.data;
}

export async function sendConversationMessage(
  conversationId: string,
  content: string
): Promise<SendMessageResponse> {
  // Align above backend's default 50s (up to 120s) multi-round tool-calling budget.
  const response = await apiClient.post<SendMessageResponse>(
    `/api/v1/ai/conversations/${conversationId}/messages`,
    { content },
    { timeout: 90000 }
  );
  return response.data;
}

export async function renameConversation(
  conversationId: string,
  title: string
): Promise<ConversationSummary> {
  const response = await apiClient.patch<ConversationSummary>(
    `/api/v1/ai/conversations/${conversationId}`,
    { title }
  );
  return response.data;
}

export async function archiveConversation(conversationId: string): Promise<ConversationSummary> {
  const response = await apiClient.post<ConversationSummary>(
    `/api/v1/ai/conversations/${conversationId}/archive`
  );
  return response.data;
}
