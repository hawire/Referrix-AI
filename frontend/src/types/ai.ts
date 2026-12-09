import type { HospitalSummary, LiaisonAssignment } from './auth';

export type ConversationStatus = 'ACTIVE' | 'ARCHIVED' | 'COMPLETED';
export type MessageRole = 'SYSTEM' | 'USER' | 'ASSISTANT' | 'TOOL';

export interface AIProviderStatus {
  provider: string;
  model: string;
  available: boolean;
  status: 'configured' | 'not_configured';
  message: string;
}

export interface ConversationMemory {
  summary_text: string | null;
  summarized_until_sequence: number;
  summarized_message_count: number;
  memory_token_estimate: number;
  model_name: string | null;
  updated_at: string;
}

export interface ConversationSummary {
  id: string;
  hospital_id: string;
  hospital: HospitalSummary | null;
  liaison_user_id: string;
  title: string;
  status: ConversationStatus;
  last_message_at: string | null;
  created_at: string;
  updated_at: string;
  message_count: number;
  has_memory_summary: boolean;
  referral_draft_id?: string | null;
}

export interface ConversationMessage {
  id: string;
  conversation_id: string;
  sender_user_id: string | null;
  role: MessageRole;
  sequence_number: number;
  content: string;
  model_name: string | null;
  token_usage: Record<string, number | null> | null;
  structured_payload: Record<string, unknown> | null;
  created_at: string;
}

export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  selected_hospital: HospitalSummary;
  active_assignments: LiaisonAssignment[];
  ai_status: AIProviderStatus;
}

export interface ConversationDetailResponse {
  conversation: ConversationSummary;
  messages: ConversationMessage[];
  messages_total: number;
  messages_limit: number;
  messages_offset: number;
  messages_has_more: boolean;
  memory: ConversationMemory | null;
  ai_status: AIProviderStatus;
}

export interface SendMessageResponse {
  conversation: ConversationSummary;
  user_message: ConversationMessage;
  assistant_message: ConversationMessage;
  memory: ConversationMemory | null;
  context_messages_used: number;
  context_summary_applied: boolean;
}
