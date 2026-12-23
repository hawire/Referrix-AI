import type { HospitalSummary, LiaisonAssignment } from './auth';

export type ConversationStatus = 'ACTIVE' | 'ARCHIVED' | 'COMPLETED';
export type MessageRole = 'SYSTEM' | 'USER' | 'ASSISTANT' | 'TOOL';
export type AISourceCategory =
  | 'referral'
  | 'hospital'
  | 'hospital_resource'
  | 'notification'
  | 'dashboard_summary'
  | 'draft';
export type VerificationFreshnessStatus =
  | 'VERIFIED'
  | 'STALE'
  | 'UNVERIFIED'
  | 'DEMO_ONLY'
  | 'UNKNOWN';
export type AIRetrievalStatusType =
  | 'not_used'
  | 'succeeded'
  | 'empty'
  | 'partial_failure'
  | 'failed';

export interface AISourceItem {
  source_id: string;
  category: AISourceCategory;
  tool_name: string;
  title: string;
  record_id: string | null;
  record_code: string | null;
  hospital_code: string | null;
  hospital_name: string | null;
  verification_status: VerificationFreshnessStatus | null;
  freshness_note: string | null;
  retrieved: boolean;
  metadata: Record<string, string | number | boolean | null>;
}

export interface AIToolStatusNotice {
  tool_name: string;
  category: AISourceCategory;
  label: string;
  message: string | null;
}

export interface AIRetrievalMetadata {
  retrieval_status: AIRetrievalStatusType;
  total_sources: number;
  truncated_sources: boolean;
  has_unverified_or_stale_resources: boolean;
  succeeded_tool_count: number;
  failed_tool_count: number;
  empty_tool_count: number;
  failed_tools: AIToolStatusNotice[];
  empty_tools: AIToolStatusNotice[];
}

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
  sources?: AISourceItem[];
  retrieval_metadata?: AIRetrievalMetadata | null;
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
