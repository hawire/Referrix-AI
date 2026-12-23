import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as aiApi from '../api/ai';
import * as authApi from '../api/auth';
import type {
  ConversationDetailResponse,
  ConversationListResponse,
  ConversationSummary,
  SendMessageResponse,
} from '../types/ai';
import type { HospitalSummary, UserProfile } from '../types/auth';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000060',
      exp: Math.floor(Date.now() / 1000) + expOffsetSeconds,
    })
  );
  return `${header}.${payload}.signature`;
}

const HOSP_TASH: HospitalSummary = {
  id: '11111111-1111-1111-1111-111111111111',
  code: 'TASH',
  name: 'Tikur Anbessa Specialized Hospital',
  city: 'Addis Ababa',
  region: 'Addis Ababa',
  facility_level: 'Comprehensive Specialized Hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
};

const HOSP_UOG: HospitalSummary = {
  id: '22222222-2222-2222-2222-222222222222',
  code: 'UOG-CSH',
  name: 'University of Gondar Comprehensive Specialized Hospital',
  city: 'Gondar',
  region: 'Amhara',
  facility_level: 'Comprehensive Specialized Hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
};

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000060',
  email: 'ref.ai@referrix.local',
  full_name: 'Dr. Abebe AI Liaison',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: '2026-11-12T05:00:00Z',
  created_at: '2026-11-12T01:00:00Z',
  liaison_assignments: [],
};

const RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000061',
  email: 'rec.ai@referrix.local',
  full_name: 'Selamawit Intake Liaison',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-11-12T05:00:00Z',
  created_at: '2026-11-12T01:00:00Z',
  liaison_assignments: [],
};

const SUPER_ADMIN_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000001',
  email: 'admin@referrix.local',
  full_name: 'Super Admin',
  role: 'SUPER_ADMIN',
  phone: null,
  primary_hospital_id: null,
  primary_hospital: null,
  is_active: true,
  last_login_at: '2026-11-12T05:00:00Z',
  created_at: '2026-11-12T01:00:00Z',
  liaison_assignments: [],
};

const MULTI_ASSIGNMENTS = [
  {
    id: 'aaaa1111-1111-1111-1111-111111111111',
    user_id: REFERRING_USER.id,
    hospital_id: HOSP_TASH.id,
    department_id: null,
    liaison_role: 'REFERRING' as const,
    is_primary: true,
    is_active: true,
    assigned_at: '2026-11-12T01:00:00Z',
    hospital: HOSP_TASH,
  },
  {
    id: 'aaaa2222-2222-2222-2222-222222222222',
    user_id: REFERRING_USER.id,
    hospital_id: HOSP_UOG.id,
    department_id: null,
    liaison_role: 'REFERRING' as const,
    is_primary: false,
    is_active: true,
    assigned_at: '2026-11-12T01:30:00Z',
    hospital: HOSP_UOG,
  },
];

const CONV_1: ConversationSummary = {
  id: 'cccc1111-1111-1111-1111-111111111111',
  hospital_id: HOSP_TASH.id,
  hospital: HOSP_TASH,
  liaison_user_id: REFERRING_USER.id,
  title: 'Urgent Cardiology Transfer Notes',
  status: 'ACTIVE',
  last_message_at: '2026-11-12T06:10:00Z',
  created_at: '2026-11-12T06:00:00Z',
  updated_at: '2026-11-12T06:10:00Z',
  message_count: 2,
  has_memory_summary: true,
};

const CONV_2: ConversationSummary = {
  id: 'cccc2222-2222-2222-2222-222222222222',
  hospital_id: HOSP_TASH.id,
  hospital: HOSP_TASH,
  liaison_user_id: REFERRING_USER.id,
  title: 'Neurosurgery Imaging Follow-Up',
  status: 'ACTIVE',
  last_message_at: '2026-11-12T05:30:00Z',
  created_at: '2026-11-12T05:00:00Z',
  updated_at: '2026-11-12T05:30:00Z',
  message_count: 1,
  has_memory_summary: false,
};

const LIST_AVAILABLE: ConversationListResponse = {
  items: [CONV_1, CONV_2],
  total: 2,
  limit: 20,
  offset: 0,
  has_more: false,
  selected_hospital: HOSP_TASH,
  active_assignments: MULTI_ASSIGNMENTS,
  ai_status: {
    provider: 'openai',
    model: 'gpt-4o-mini',
    available: true,
    status: 'configured',
    message: "Backend AI provider 'openai' (model 'gpt-4o-mini') is configured.",
  },
};

const DETAIL_1: ConversationDetailResponse = {
  conversation: CONV_1,
  messages: [
    {
      id: 'dddd1111-1111-1111-1111-111111111111',
      conversation_id: CONV_1.id,
      sender_user_id: REFERRING_USER.id,
      role: 'USER',
      sequence_number: 1,
      content: 'Need preparation checklist for cardiology ICU transfer.',
      model_name: null,
      token_usage: null,
      structured_payload: null,
      created_at: '2026-11-12T06:01:00Z',
    },
    {
      id: 'dddd2222-2222-2222-2222-222222222222',
      conversation_id: CONV_1.id,
      sender_user_id: null,
      role: 'ASSISTANT',
      sequence_number: 2,
      content: 'Advisory checklist: confirm recent ECG, baseline vitals, and required monitoring.',
      model_name: 'gpt-4o-mini',
      token_usage: { total_tokens: 140 },
      structured_payload: { advisory_only: true },
      created_at: '2026-11-12T06:01:05Z',
    },
  ],
  messages_total: 2,
  messages_limit: 50,
  messages_offset: 0,
  messages_has_more: false,
  memory: {
    summary_text: 'Earlier turn summarized: urgent cardiology transfer checklist.',
    summarized_until_sequence: 1,
    summarized_message_count: 1,
    memory_token_estimate: 180,
    model_name: 'gpt-4o-mini',
    updated_at: '2026-11-12T06:01:05Z',
  },
  ai_status: LIST_AVAILABLE.ai_status,
};

const DETAIL_2: ConversationDetailResponse = {
  conversation: CONV_2,
  messages: [],
  messages_total: 0,
  messages_limit: 50,
  messages_offset: 0,
  messages_has_more: false,
  memory: null,
  ai_status: LIST_AVAILABLE.ai_status,
};

function authenticateAs(user: UserProfile) {
  window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
  vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(user);
}

function renderRoute(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('Phase 6: AI Assistant Chat Workspace & Conversation Memory', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('renders empty conversation workspace and unavailable provider banner when unconfigured', async () => {
    authenticateAs(RECEIVING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
      has_more: false,
      selected_hospital: HOSP_UOG,
      active_assignments: [MULTI_ASSIGNMENTS[1]],
      ai_status: {
        provider: 'openai',
        model: 'gpt-4o-mini',
        available: false,
        status: 'not_configured',
        message: 'AI assistant is not configured on the backend: set OPENAI_API_KEY.',
      },
    });

    renderRoute('/receiving/assistant');

    await waitFor(() => {
      expect(screen.getByText('No Conversation Selected')).toBeInTheDocument();
    });
    expect(screen.getByText(/AI Provider Unavailable/i)).toBeInTheDocument();
    expect(screen.getByText(/set OPENAI_API_KEY/i)).toBeInTheDocument();
    expect(screen.getByText(/Clinical Safety Notice:/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Start New Conversation/i })).toBeInTheDocument();
  });

  it('renders history, switches threads, sends message with loading state, and retries errors', async () => {
    authenticateAs(REFERRING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue(LIST_AVAILABLE);
    const detailSpy = vi
      .spyOn(aiApi, 'fetchConversationDetail')
      .mockResolvedValueOnce(DETAIL_1)
      .mockResolvedValueOnce(DETAIL_2);

    let resolveSend!: (val: SendMessageResponse) => void;
    const delayedSend = new Promise<SendMessageResponse>((resolve) => {
      resolveSend = resolve;
    });

    const sendSpy = vi
      .spyOn(aiApi, 'sendConversationMessage')
      .mockRejectedValueOnce({
        isAxiosError: true,
        response: {
          status: 504,
          data: { detail: 'The AI provider timed out before completing a response.' },
        },
      })
      .mockReturnValueOnce(delayedSend);

    const user = userEvent.setup();
    renderRoute('/referring/assistant');

    await waitFor(() => {
      expect(
        screen.getByText('Advisory checklist: confirm recent ECG, baseline vitals, and required monitoring.')
      ).toBeInTheDocument();
    });

    // Switch conversation to empty CONV_2
    await user.click(screen.getByRole('button', { name: /Neurosurgery Imaging Follow-Up/i }));
    await waitFor(() => {
      expect(detailSpy).toHaveBeenCalledWith(CONV_2.id, { limit: 50, offset: 0 });
    });
    expect(screen.getByText(/Ready for Referral Coordination Context/i)).toBeInTheDocument();

    // Send triggers error, displays Retry button, retries with loading state & renders response
    const input = screen.getByLabelText(/Message to AI Assistant/i);
    await user.type(input, 'Draft coordination summary request');
    await user.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/timed out/i);
    });

    await user.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(/Generating AI advisory response/i);
    });

    resolveSend({
      conversation: { ...CONV_2, title: 'Draft coordination summary request', message_count: 2 },
      user_message: {
        id: 'eeee1111-1111-1111-1111-111111111111',
        conversation_id: CONV_2.id,
        sender_user_id: REFERRING_USER.id,
        role: 'USER',
        sequence_number: 1,
        content: 'Draft coordination summary request',
        model_name: null,
        token_usage: null,
        structured_payload: null,
        created_at: '2026-11-12T06:20:00Z',
      },
      assistant_message: {
        id: 'eeee2222-2222-2222-2222-222222222222',
        conversation_id: CONV_2.id,
        sender_user_id: null,
        role: 'ASSISTANT',
        sequence_number: 2,
        content: 'Here are suggested coordination fields to prepare for hospital review.',
        model_name: 'gpt-4o-mini',
        token_usage: { total_tokens: 95 },
        structured_payload: { advisory_only: true },
        created_at: '2026-11-12T06:20:03Z',
      },
      memory: null,
      context_messages_used: 0,
      context_summary_applied: false,
    });

    await waitFor(() => {
      expect(
        screen.getByText('Here are suggested coordination fields to prepare for hospital review.')
      ).toBeInTheDocument();
    });
    expect(sendSpy).toHaveBeenCalledTimes(2);
  });

  it('supports starting, renaming, archiving conversations and enforcing role restrictions', async () => {
    authenticateAs(REFERRING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue({
      ...LIST_AVAILABLE,
      items: [CONV_1],
      total: 1,
    });
    vi.spyOn(aiApi, 'fetchConversationDetail').mockResolvedValue(DETAIL_1);
    const createSpy = vi.spyOn(aiApi, 'createConversation').mockResolvedValue({
      ...CONV_2,
      title: 'New Patient Referral Conversation',
      message_count: 0,
    });
    const renameSpy = vi.spyOn(aiApi, 'renameConversation').mockResolvedValue({
      ...CONV_2,
      title: 'Pediatric Cardiac Consult',
      message_count: 0,
    });
    const archiveSpy = vi.spyOn(aiApi, 'archiveConversation').mockResolvedValue({
      ...CONV_2,
      title: 'Pediatric Cardiac Consult',
      status: 'ARCHIVED',
      message_count: 0,
    });

    const user = userEvent.setup();
    const view = renderRoute('/referring/assistant');

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Urgent Cardiology Transfer Notes' })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /New Conversation/i }));
    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({ hospital_id: HOSP_TASH.id });
    });

    await user.click(screen.getByRole('button', { name: /Rename conversation/i }));
    const titleInput = screen.getByLabelText('Conversation title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Pediatric Cardiac Consult');
    await user.click(screen.getByRole('button', { name: /Save conversation title/i }));

    await waitFor(() => {
      expect(renameSpy).toHaveBeenCalledWith(CONV_2.id, 'Pediatric Cardiac Consult');
    });

    await user.click(screen.getByRole('button', { name: /^Archive$/i }));
    await user.click(screen.getByRole('button', { name: /Archive Conversation/i }));
    await waitFor(() => {
      expect(archiveSpy).toHaveBeenCalledWith(CONV_2.id);
    });

    view.unmount();
    vi.restoreAllMocks();

    // Super Admin blocked from liaison assistant routes; any liaison can open receiving assistant
    authenticateAs(SUPER_ADMIN_USER);
    const adminCheck = renderRoute('/referring/assistant');
    await waitFor(() => {
      expect(screen.getByText('Access Restricted')).toBeInTheDocument();
    });
    adminCheck.unmount();
    vi.restoreAllMocks();

    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue({
      ...LIST_AVAILABLE,
      items: [],
      total: 0,
    });
    authenticateAs(REFERRING_USER);
    renderRoute('/receiving/assistant');
    await waitFor(() => {
      expect(screen.getByText(/Hospital-Scoped AI Receiving Consultation Workspace/i)).toBeInTheDocument();
    });
  });
});
