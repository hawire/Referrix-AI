import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import * as aiApi from '../api/ai';
import * as authApi from '../api/auth';
import { apiClient } from '../api/client';
import { AuthProvider } from '../auth/AuthContext';
import { AIMessageBubble } from '../components/chat/AIMessageBubble';
import type {
  ConversationDetailResponse,
  ConversationListResponse,
  ConversationMessage,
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
  is_demo_seed: false,
  data_origin: 'VERIFIED_OPERATIONAL',
};

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000060',
  email: 'ref.sources@referrix.local',
  full_name: 'Dr. Abebe Sources',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: '2026-12-19T05:00:00Z',
  created_at: '2026-12-19T01:00:00Z',
  liaison_assignments: [],
};

function makeAssistantMessage(overrides: Partial<ConversationMessage>): ConversationMessage {
  return {
    id: 'msg-1',
    conversation_id: 'conv-1',
    sender_user_id: null,
    role: 'ASSISTANT',
    sequence_number: 2,
    content: 'Assistant response content.',
    model_name: 'gemini-3.5-flash-lite',
    token_usage: null,
    structured_payload: { advisory_only: true },
    created_at: '2026-12-19T08:00:00Z',
    ...overrides,
  };
}

describe('Phase 4 Checkpoint 4: AI Sources, Verification Badges & Error Presentation', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('expands source panel, expands per-source details, and distinguishes all 5 verification statuses', async () => {
    const user = userEvent.setup();
    const msg = makeAssistantMessage({
      content: 'Checked TASH resources and referral REF-2026-0042.',
      sources: [
        {
          source_id: 'referral:ref-1',
          category: 'referral',
          tool_name: 'search_referrals',
          title: 'Referral REF-2026-0042 (PENDING_REVIEW)',
          record_id: 'ref-uuid-42',
          record_code: 'REF-2026-0042',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: null,
          freshness_note: null,
          retrieved: true,
          metadata: { status: 'PENDING_REVIEW', urgency_level: 'URGENT' },
        },
        {
          source_id: 'hospital_resource:r1',
          category: 'hospital_resource',
          tool_name: 'get_hospital_resources',
          title: 'Adult ICU Bed — TASH',
          record_id: 'res-1',
          record_code: 'ICU-01',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: 'VERIFIED',
          freshness_note: 'Verified 1h ago.',
          retrieved: true,
          metadata: { capacity: '3/8 beds' },
        },
        {
          source_id: 'hospital_resource:r2',
          category: 'hospital_resource',
          tool_name: 'get_hospital_resources',
          title: 'Ventilator — TASH',
          record_id: 'res-2',
          record_code: 'VENT-02',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: 'STALE',
          freshness_note: 'Last verified 5 days ago — outdated.',
          retrieved: true,
          metadata: { availability_status: 'LIMITED' },
        },
        {
          source_id: 'hospital_resource:r3',
          category: 'hospital_resource',
          tool_name: 'get_hospital_resources',
          title: 'CT Scanner — TASH',
          record_id: 'res-3',
          record_code: 'CT-01',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: 'UNVERIFIED',
          freshness_note: null,
          retrieved: true,
          metadata: {},
        },
        {
          source_id: 'hospital_resource:r4',
          category: 'hospital_resource',
          tool_name: 'get_hospital_resources',
          title: 'Demo NICU — TASH',
          record_id: 'res-4',
          record_code: 'DEMO-01',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: 'DEMO_ONLY',
          freshness_note: 'Demonstration seed data.',
          retrieved: true,
          metadata: {},
        },
        {
          source_id: 'hospital_resource:r5',
          category: 'hospital_resource',
          tool_name: 'get_hospital_resources',
          title: 'Isolation Bed — TASH',
          record_id: 'res-5',
          record_code: 'ISO-01',
          hospital_code: 'TASH',
          hospital_name: 'Tikur Anbessa Specialized Hospital',
          verification_status: 'UNKNOWN',
          freshness_note: null,
          retrieved: true,
          metadata: {},
        },
      ],
      retrieval_metadata: {
        retrieval_status: 'succeeded',
        total_sources: 6,
        truncated_sources: false,
        has_unverified_or_stale_resources: true,
        succeeded_tool_count: 2,
        failed_tool_count: 0,
        empty_tool_count: 0,
        failed_tools: [],
        empty_tools: [],
      },
    });

    render(<AIMessageBubble message={msg} />);

    // Collapsed initially; header & caution visible
    const toggleBtn = screen.getByRole('button', { name: /Database Sources \(6\)/i });
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');
    expect(screen.getByText(/Includes unverified \/ stale \/ demo resources/i)).toBeInTheDocument();
    expect(screen.queryByText('Adult ICU Bed — TASH')).not.toBeInTheDocument();

    // Expand source list
    await user.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Referral REF-2026-0042 (PENDING_REVIEW)')).toBeInTheDocument();
    expect(screen.getByText('Adult ICU Bed — TASH')).toBeInTheDocument();
    expect(screen.getByText('Verified · Current')).toBeInTheDocument();
    expect(screen.getByText('Stale · Outdated')).toBeInTheDocument();
    expect(screen.getByText('Unverified')).toBeInTheDocument();
    expect(screen.getByText('Demo Data Only')).toBeInTheDocument();
    expect(screen.getByText('Unknown')).toBeInTheDocument();

    // Expand individual source details & collapse back
    const detailBtns = screen.getAllByRole('button', { name: /^Details$/i });
    await user.click(detailBtns[0]);
    expect(screen.getByText('ref-uuid-42')).toBeInTheDocument();
    expect(screen.getByText('PENDING_REVIEW')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: /Hide details/i }));
    expect(screen.queryByText('ref-uuid-42')).not.toBeInTheDocument();
  });

  it('honestly presents general no-retrieval, empty search, partial failure, and total failure states', async () => {
    const user = userEvent.setup();

    // 1. Not used (general conversation)
    const { rerender } = render(
      <AIMessageBubble
        message={makeAssistantMessage({
          sources: [],
          retrieval_metadata: {
            retrieval_status: 'not_used',
            total_sources: 0,
            truncated_sources: false,
            has_unverified_or_stale_resources: false,
            succeeded_tool_count: 0,
            failed_tool_count: 0,
            empty_tool_count: 0,
            failed_tools: [],
            empty_tools: [],
          },
        })}
      />
    );
    expect(screen.getByText(/Answered without database retrieval/i)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Database Sources/i })).not.toBeInTheDocument();

    // 2. Empty search (distinct from system error!)
    rerender(
      <AIMessageBubble
        message={makeAssistantMessage({
          sources: [],
          retrieval_metadata: {
            retrieval_status: 'empty',
            total_sources: 0,
            truncated_sources: false,
            has_unverified_or_stale_resources: false,
            succeeded_tool_count: 1,
            failed_tool_count: 0,
            empty_tool_count: 1,
            failed_tools: [],
            empty_tools: [
              {
                tool_name: 'search_referrals',
                category: 'referral',
                label: 'Referral search',
                message: 'No matching authorized records found.',
              },
            ],
          },
        })}
      />
    );
    expect(screen.getByRole('status')).toHaveTextContent(/Database checked · No matching records found/i);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    // 3. Partial failure: failed tool alert + succeeded source card
    rerender(
      <AIMessageBubble
        message={makeAssistantMessage({
          sources: [
            {
              source_id: 'hospital:h1',
              category: 'hospital',
              tool_name: 'search_hospital_network',
              title: 'Tikur Anbessa Specialized Hospital (TASH)',
              record_id: 'h1',
              record_code: 'TASH',
              hospital_code: 'TASH',
              hospital_name: 'Tikur Anbessa Specialized Hospital',
              verification_status: null,
              freshness_note: null,
              retrieved: true,
              metadata: { city: 'Addis Ababa' },
            },
          ],
          retrieval_metadata: {
            retrieval_status: 'partial_failure',
            total_sources: 1,
            truncated_sources: false,
            has_unverified_or_stale_resources: false,
            succeeded_tool_count: 1,
            failed_tool_count: 1,
            empty_tool_count: 0,
            failed_tools: [
              {
                tool_name: 'get_hospital_resources',
                category: 'hospital_resource',
                label: 'Hospital resource availability',
                message: 'Database retrieval failed; requested records could not be confirmed.',
              },
            ],
            empty_tools: [],
          },
        })}
      />
    );
    expect(screen.getByRole('alert')).toHaveTextContent(/Partial retrieval failure: 1 lookup\(s\) failed/i);
    expect(screen.getByRole('alert')).toHaveTextContent(/Hospital resource availability/i);
    await user.click(screen.getByRole('button', { name: /Database Sources \(1\)/i }));
    expect(screen.getByText('Tikur Anbessa Specialized Hospital (TASH)')).toBeInTheDocument();

    // 4. Complete retrieval failure: error alert, zero sources, explicit distinction from empty
    rerender(
      <AIMessageBubble
        message={makeAssistantMessage({
          sources: [],
          retrieval_metadata: {
            retrieval_status: 'failed',
            total_sources: 0,
            truncated_sources: false,
            has_unverified_or_stale_resources: false,
            succeeded_tool_count: 0,
            failed_tool_count: 1,
            empty_tool_count: 0,
            failed_tools: [
              {
                tool_name: 'search_referrals',
                category: 'referral',
                label: 'Referral search',
                message: 'Database retrieval failed; requested records could not be confirmed.',
              },
            ],
            empty_tools: [],
          },
        })}
      />
    );
    expect(screen.getByRole('alert')).toHaveTextContent(/Database retrieval failed/i);
    expect(screen.getByRole('alert')).toHaveTextContent(/Do not treat this failure as an empty search result/i);
    expect(screen.queryByRole('button', { name: /Database Sources/i })).not.toBeInTheDocument();
  });

  it('integrates database sources inside AIConversationWorkspace when sending messages', async () => {
    window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(REFERRING_USER);

    const conv: ConversationSummary = {
      id: 'conv-cp4-1',
      hospital_id: HOSP_TASH.id,
      hospital: HOSP_TASH,
      liaison_user_id: REFERRING_USER.id,
      title: 'Resource Verification Query',
      status: 'ACTIVE',
      last_message_at: '2026-12-19T08:00:00Z',
      created_at: '2026-12-19T07:55:00Z',
      updated_at: '2026-12-19T08:00:00Z',
      message_count: 0,
      has_memory_summary: false,
    };

    const listResp: ConversationListResponse = {
      items: [conv],
      total: 1,
      limit: 20,
      offset: 0,
      has_more: false,
      selected_hospital: HOSP_TASH,
      active_assignments: [
        {
          id: 'assign-1',
          user_id: REFERRING_USER.id,
          hospital_id: HOSP_TASH.id,
          department_id: null,
          liaison_role: 'REFERRING',
          is_primary: true,
          is_active: true,
          assigned_at: '2026-12-19T01:00:00Z',
          hospital: HOSP_TASH,
        },
      ],
      ai_status: {
        provider: 'gemini',
        model: 'gemini-3.5-flash-lite',
        available: true,
        status: 'configured',
        message: 'Gemini configured.',
      },
    };

    const emptyDetail: ConversationDetailResponse = {
      conversation: conv,
      messages: [],
      messages_total: 0,
      messages_limit: 50,
      messages_offset: 0,
      messages_has_more: false,
      memory: null,
      ai_status: listResp.ai_status,
    };

    const sendResp: SendMessageResponse = {
      conversation: { ...conv, message_count: 2 },
      user_message: {
        id: 'u-1',
        conversation_id: conv.id,
        sender_user_id: REFERRING_USER.id,
        role: 'USER',
        sequence_number: 1,
        content: 'Do we have verified ICU beds at TASH?',
        model_name: null,
        token_usage: null,
        structured_payload: null,
        created_at: '2026-12-19T08:01:00Z',
      },
      assistant_message: makeAssistantMessage({
        id: 'a-1',
        conversation_id: conv.id,
        content: 'TASH currently lists 3 of 8 Adult ICU beds verified available.',
        sources: [
          {
            source_id: 'hospital_resource:icu-1',
            category: 'hospital_resource',
            tool_name: 'get_hospital_resources',
            title: 'Adult ICU — TASH',
            record_id: 'icu-1',
            record_code: 'TASH-ICU',
            hospital_code: 'TASH',
            hospital_name: 'Tikur Anbessa Specialized Hospital',
            verification_status: 'VERIFIED',
            freshness_note: 'Verified 15 minutes ago.',
            retrieved: true,
            metadata: { availability_status: 'AVAILABLE', capacity: '3/8 beds' },
          },
        ],
        retrieval_metadata: {
          retrieval_status: 'succeeded',
          total_sources: 1,
          truncated_sources: false,
          has_unverified_or_stale_resources: false,
          succeeded_tool_count: 1,
          failed_tool_count: 0,
          empty_tool_count: 0,
          failed_tools: [],
          empty_tools: [],
        },
      }),
      memory: null,
      context_messages_used: 0,
      context_summary_applied: false,
    };

    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue(listResp);
    vi.spyOn(aiApi, 'fetchConversationDetail').mockResolvedValue(emptyDetail);
    vi.spyOn(aiApi, 'sendConversationMessage').mockResolvedValue(sendResp);

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/referring/assistant']}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Ready for Referral Coordination Context/i)).toBeInTheDocument();
    });

    await user.type(
      screen.getByLabelText(/Message to AI Assistant/i),
      'Do we have verified ICU beds at TASH?'
    );
    await user.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => {
      expect(
        screen.getByText('TASH currently lists 3 of 8 Adult ICU beds verified available.')
      ).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Database Sources \(1\)/i }));
    expect(screen.getByText('Adult ICU — TASH')).toBeInTheDocument();
    expect(screen.getByText('Verified · Current')).toBeInTheDocument();
  });

  it('handles HTTP 422 PII rejection cleanly and aligns sendConversationMessage client timeout', async () => {
    const postSpy = vi.spyOn(apiClient, 'post').mockResolvedValueOnce({ data: {} });
    await aiApi.sendConversationMessage('conv-timeout-1', 'Check cardiology resources');
    expect(postSpy).toHaveBeenCalledWith(
      '/api/v1/ai/conversations/conv-timeout-1/messages',
      { content: 'Check cardiology resources' },
      { timeout: 90000 }
    );
    postSpy.mockRestore();

    window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(REFERRING_USER);

    const conv: ConversationSummary = {
      id: 'conv-pii-422',
      hospital_id: HOSP_TASH.id,
      hospital: HOSP_TASH,
      liaison_user_id: REFERRING_USER.id,
      title: 'PII Guard UX',
      status: 'ACTIVE',
      last_message_at: '2026-12-19T08:00:00Z',
      created_at: '2026-12-19T07:55:00Z',
      updated_at: '2026-12-19T08:00:00Z',
      message_count: 0,
      has_memory_summary: false,
    };
    const listResp: ConversationListResponse = {
      items: [conv],
      total: 1,
      limit: 20,
      offset: 0,
      has_more: false,
      selected_hospital: HOSP_TASH,
      active_assignments: [
        {
          id: 'assign-1',
          user_id: REFERRING_USER.id,
          hospital_id: HOSP_TASH.id,
          department_id: null,
          liaison_role: 'REFERRING',
          is_primary: true,
          is_active: true,
          assigned_at: '2026-12-19T01:00:00Z',
          hospital: HOSP_TASH,
        },
      ],
      ai_status: {
        provider: 'gemini',
        model: 'gemini-3.5-flash-lite',
        available: true,
        status: 'configured',
        message: 'Gemini configured.',
      },
    };
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue(listResp);
    vi.spyOn(aiApi, 'fetchConversationDetail').mockResolvedValue({
      conversation: conv,
      messages: [],
      messages_total: 0,
      messages_limit: 50,
      messages_offset: 0,
      messages_has_more: false,
      memory: null,
      ai_status: listResp.ai_status,
    });
    vi.spyOn(aiApi, 'sendConversationMessage').mockRejectedValueOnce({
      isAxiosError: true,
      response: {
        status: 422,
        data: {
          detail:
            'Message rejected: suspected direct patient identifying information (phone number) detected.',
        },
      },
    });

    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/referring/assistant']}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/Do not enter patient names, IDs, phones/i)).toBeInTheDocument();
    });

    const input = screen.getByLabelText(/Message to AI Assistant/i) as HTMLTextAreaElement;
    await user.type(input, 'Call +251911223344');
    await user.click(screen.getByRole('button', { name: /^Send$/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /suspected direct patient identifying information/i
      );
    });
    // HTTP 422 validation block does not show blind Retry and keeps draft editable
    expect(screen.queryByRole('button', { name: /Retry/i })).not.toBeInTheDocument();
    expect(input.value).toBe('Call +251911223344');
  });
});
