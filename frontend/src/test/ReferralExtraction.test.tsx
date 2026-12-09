import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as aiApi from '../api/ai';
import * as authApi from '../api/auth';
import * as extractionApi from '../api/extraction';
import type {
  ConversationDetailResponse,
  ConversationListResponse,
  ConversationSummary,
} from '../types/ai';
import type { HospitalSummary, UserProfile } from '../types/auth';
import type {
  ExtractedFieldNode,
  ReferralDraftDetail,
  StructuredReferralData,
} from '../types/extraction';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000070',
      exp: Math.floor(Date.now() / 1000) + expOffsetSeconds,
    })
  );
  return `${header}.${payload}.signature`;
}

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

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000070',
  email: 'ref.extract@referrix-health.org',
  full_name: 'Dr. Dawit Referring',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-11-12T06:00:00Z',
  created_at: '2026-11-12T01:00:00Z',
  liaison_assignments: [],
};

const RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000071',
  email: 'rec.extract@referrix-health.org',
  full_name: 'Marta Receiving',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: '2026-11-12T06:00:00Z',
  created_at: '2026-11-12T01:00:00Z',
  liaison_assignments: [],
};

const CONV_SUMMARY: ConversationSummary = {
  id: 'cccc7777-7777-7777-7777-777777777777',
  hospital_id: HOSP_UOG.id,
  hospital: HOSP_UOG,
  liaison_user_id: REFERRING_USER.id,
  title: 'Chest Pain Cardiology Transfer',
  status: 'ACTIVE',
  last_message_at: '2026-11-12T07:00:00Z',
  created_at: '2026-11-12T06:55:00Z',
  updated_at: '2026-11-12T07:00:00Z',
  message_count: 2,
  has_memory_summary: false,
  referral_draft_id: null,
};

function makeNode(
  partial: Partial<ExtractedFieldNode> = {}
): ExtractedFieldNode {
  return {
    value: null,
    source_message_sequences: [],
    source_quote: null,
    certainty: null,
    verification_status: 'MISSING',
    original_ai_value: null,
    conflicting_values: [],
    conflict_note: null,
    ...partial,
  };
}

function buildSampleStructuredData(): StructuredReferralData {
  return {
    patient_identification: {
      patient_full_name: makeNode(),
      patient_id: makeNode(),
      age: makeNode({
        value: '45 years',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: '45 years',
      }),
      date_of_birth: makeNode(),
      sex: makeNode({
        value: 'MALE',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: 'MALE',
      }),
      phone_number: makeNode(),
      address: makeNode(),
    },
    clinical_presentation: {
      chief_complaint: makeNode({
        value: 'Chest pain and shortness of breath',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: 'Chest pain and shortness of breath',
      }),
      presenting_symptoms: makeNode({
        value: ['chest pain', 'shortness of breath'],
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: ['chest pain', 'shortness of breath'],
      }),
      symptom_duration: makeNode({
        value: '2 days',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: '2 days',
      }),
      symptom_onset: makeNode(),
      relevant_medical_history: makeNode(),
      relevant_surgical_history: makeNode(),
      examination_findings: makeNode(),
      clinical_observations: makeNode({
        value: null,
        verification_status: 'CONFLICTING',
        conflicting_values: [
          { value: 'BP 150/95 in ER', source_message_sequences: [1], source_quote: null },
          { value: 'BP 130/85 at triage', source_message_sequences: [3], source_quote: null },
        ],
        conflict_note: 'Conflicting blood pressure notes reported across messages.',
      }),
    },
    vital_signs: {
      blood_pressure: makeNode({
        value: { value: '150/95', unit: 'mmHg', original_text: '150/95' },
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: { value: '150/95', unit: 'mmHg', original_text: '150/95' },
      }),
      heart_rate: makeNode(),
      respiratory_rate: makeNode(),
      temperature: makeNode(),
      oxygen_saturation: makeNode(),
      weight: makeNode(),
      height: makeNode(),
    },
    investigations_and_treatment: {
      laboratory_results: makeNode(),
      imaging_results: makeNode(),
      other_investigations: makeNode(),
      current_medications: makeNode(),
      known_allergies: makeNode(),
      treatment_already_provided: makeNode(),
    },
    referral_details: {
      referral_reason: makeNode({
        value: 'Needs cardiology evaluation unavailable locally',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: 'Needs cardiology evaluation unavailable locally',
      }),
      requested_specialty: makeNode({
        value: 'Cardiology',
        source_message_sequences: [1],
        certainty: 'HIGH',
        verification_status: 'AI_EXTRACTED',
        original_ai_value: 'Cardiology',
      }),
      requested_department: makeNode(),
      requested_service: makeNode(),
      referring_hospital_id: makeNode({
        value: HOSP_UOG.id,
        certainty: 'HIGH',
        verification_status: 'HUMAN_VERIFIED',
        original_ai_value: HOSP_UOG.id,
      }),
      destination_hospital_id: makeNode(),
      urgency_level: makeNode({
        value: 'URGENT',
        source_message_sequences: [1],
        certainty: 'MEDIUM',
        verification_status: 'NEEDS_VERIFICATION',
        original_ai_value: 'URGENT',
      }),
      relevant_clinical_context: makeNode(),
    },
  };
}

const EXTRACTED_DRAFT: ReferralDraftDetail = {
  id: 'dddd7777-7777-7777-7777-777777777777',
  conversation_id: CONV_SUMMARY.id,
  referring_hospital_id: HOSP_UOG.id,
  referring_hospital: HOSP_UOG,
  destination_hospital_id: null,
  created_by_user_id: REFERRING_USER.id,
  required_specialty_id: '55555555-5555-5555-5555-555555555555',
  required_specialty_name: 'Cardiology',
  extraction_status: 'HAS_CONFLICTS',
  structured_data: buildSampleStructuredData(),
  original_extracted_data: buildSampleStructuredData(),
  missing_fields: ['patient_identification.patient_full_name', 'vital_signs.oxygen_saturation'],
  conflicting_fields: [
    {
      field_path: 'clinical_presentation.clinical_observations',
      field_label: 'Clinical Observations',
      candidates: [
        { value: 'BP 150/95 in ER', source_message_sequences: [1], source_quote: null },
        { value: 'BP 130/85 at triage', source_message_sequences: [3], source_quote: null },
      ],
      prompt_for_liaison: 'Conflicting blood pressure notes reported across messages.',
      resolved: false,
    },
  ],
  fields_requiring_verification: ['referral_details.urgency_level'],
  validation_errors: ['Verify referral_details.urgency_level'],
  follow_up_questions: ['Conflicting blood pressure notes reported across messages.'],
  summary: {
    extracted_fields_count: 8,
    missing_fields_count: 26,
    needs_verification_count: 1,
    conflicting_fields_count: 1,
    human_verified_count: 0,
    human_corrected_count: 0,
  },
  preserved_human_fields: [],
  is_validated: false,
  validated_at: null,
  last_extracted_at: '2026-11-12T07:05:00Z',
  last_extracted_model: 'gpt-4o-mini',
  created_at: '2026-11-12T07:05:00Z',
  updated_at: '2026-11-12T07:05:00Z',
  advisory_notice:
    'Administrative and informational assistance only. AI extraction does not diagnose, prescribe, validate clinical eligibility, or approve/submit referrals.',
};

const CONV_LIST: ConversationListResponse = {
  items: [CONV_SUMMARY],
  total: 1,
  limit: 20,
  offset: 0,
  has_more: false,
  selected_hospital: HOSP_UOG,
  active_assignments: [
    {
      id: 'aaaa1111-1111-1111-1111-111111111111',
      user_id: REFERRING_USER.id,
      hospital_id: HOSP_UOG.id,
      department_id: null,
      liaison_role: 'REFERRING',
      is_primary: true,
      is_active: true,
      assigned_at: '2026-11-12T01:00:00Z',
      hospital: HOSP_UOG,
    },
  ],
  ai_status: {
    provider: 'openai',
    model: 'gpt-4o-mini',
    available: true,
    status: 'configured',
    message: "Backend AI provider 'openai' (model 'gpt-4o-mini') is configured.",
  },
};

const CONV_DETAIL: ConversationDetailResponse = {
  conversation: CONV_SUMMARY,
  messages: [
    {
      id: 'mmmm1111-1111-1111-1111-111111111111',
      conversation_id: CONV_SUMMARY.id,
      sender_user_id: REFERRING_USER.id,
      role: 'USER',
      sequence_number: 1,
      content: '45-year-old male with chest pain and shortness of breath for two days, BP 150/95.',
      model_name: null,
      token_usage: null,
      structured_payload: null,
      created_at: '2026-11-12T06:58:00Z',
    },
    {
      id: 'mmmm2222-2222-2222-2222-222222222222',
      conversation_id: CONV_SUMMARY.id,
      sender_user_id: null,
      role: 'ASSISTANT',
      sequence_number: 2,
      content: 'Advisory note recorded. Please extract referral details when ready.',
      model_name: 'gpt-4o-mini',
      token_usage: null,
      structured_payload: { advisory_only: true },
      created_at: '2026-11-12T06:58:05Z',
    },
  ],
  messages_total: 2,
  messages_limit: 50,
  messages_offset: 0,
  messages_has_more: false,
  memory: null,
  ai_status: CONV_LIST.ai_status,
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

describe('Phase 7: Referral Information Extraction & Draft Workspace', () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('extracts structured referral draft, shows loading/error/conflicts/missing badges, edits, saves, and re-extracts', async () => {
    authenticateAs(REFERRING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue(CONV_LIST);
    vi.spyOn(aiApi, 'fetchConversationDetail').mockResolvedValue(CONV_DETAIL);

    let resolveExtract!: (val: ReferralDraftDetail) => void;
    const delayedExtract = new Promise<ReferralDraftDetail>((resolve) => {
      resolveExtract = resolve;
    });

    const extractSpy = vi
      .spyOn(extractionApi, 'extractConversationReferral')
      .mockRejectedValueOnce({
        isAxiosError: true,
        response: { status: 503, data: { detail: 'AI provider unavailable for extraction.' } },
      })
      .mockReturnValueOnce(delayedExtract);

    const correctedData = buildSampleStructuredData();
    correctedData.patient_identification.age = makeNode({
      value: '46 years',
      source_message_sequences: [1],
      certainty: 'HIGH',
      verification_status: 'HUMAN_CORRECTED',
      original_ai_value: '45 years',
    });

    const savedDraft: ReferralDraftDetail = {
      ...EXTRACTED_DRAFT,
      structured_data: correctedData,
      summary: {
        ...EXTRACTED_DRAFT.summary,
        human_corrected_count: 1,
      },
    };
    const updateSpy = vi
      .spyOn(extractionApi, 'updateReferralDraft')
      .mockRejectedValueOnce({
        isAxiosError: true,
        response: {
          status: 422,
          data: { detail: "Invalid blood_pressure format; expected systolic/diastolic mmHg such as '150/95'." },
        },
      })
      .mockResolvedValueOnce(savedDraft);

    const reextractedDraft: ReferralDraftDetail = {
      ...savedDraft,
      preserved_human_fields: ['patient_identification.age'],
    };
    const reextractSpy = vi
      .spyOn(extractionApi, 'reextractReferralDraft')
      .mockResolvedValue(reextractedDraft);

    const user = userEvent.setup();
    renderRoute('/referring/assistant');

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Extract Referral Information/i })).toBeInTheDocument();
    });

    // 1. First click surfaces extraction error cleanly
    await user.click(screen.getByRole('button', { name: /Extract Referral Information/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/AI provider unavailable/i);
    });

    // 2. Retry click enters loading state then resolves into 6-section form
    await user.click(screen.getByRole('button', { name: /Extract Referral Information/i }));
    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(
        /Extracting referral information into structured draft/i
      );
    });

    resolveExtract(EXTRACTED_DRAFT);

    await waitFor(() => {
      expect(screen.getByRole('heading', { name: '1. Patient Information' })).toBeInTheDocument();
    });
    expect(screen.getByRole('heading', { name: '2. Clinical Presentation' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '3. Vital Signs' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '4. Medical History' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '5. Investigations and Medications' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: '6. Referral Information' })).toBeInTheDocument();

    // Missing & conflict indicators rendered with explicit text labels (not color alone)
    expect(screen.getAllByText('Missing Info').length).toBeGreaterThan(0);
    expect(screen.getByText(/Conflicting Information Detected \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText('Conflicting Info')).toBeInTheDocument();
    expect(screen.getByLabelText(/Blood Pressure/i)).toHaveValue('150/95');

    // 3. Invalid edit surfaces backend 422 error without losing state, then valid edit saves cleanly
    const bpInput = screen.getByLabelText(/Blood Pressure/i);
    await user.clear(bpInput);
    await user.type(bpInput, 'high');
    await user.click(screen.getByRole('button', { name: /Save Draft/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/Invalid blood_pressure format/i);
    });

    await user.clear(bpInput);
    await user.type(bpInput, '150/95');
    const ageInput = screen.getByLabelText(/^Age$/i);
    await user.clear(ageInput);
    await user.type(ageInput, '46 years');
    await user.click(screen.getByRole('button', { name: /Save Draft/i }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenLastCalledWith(EXTRACTED_DRAFT.id, [
        {
          path: 'patient_identification.age',
          value: '46 years',
          mark_verified: true,
          resolve_conflict: false,
        },
      ]);
    });
    expect(screen.getByText('Human Corrected')).toBeInTheDocument();
    expect(screen.getByText(/Original AI value: 45 years/i)).toBeInTheDocument();

    // 4. Re-extract opens safety confirmation dialog & preserves human edits
    await user.click(screen.getByRole('button', { name: /Re-extract from Conversation/i }));
    expect(
      screen.getByText(/preserving all 1 human-verified or human-corrected/i)
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Confirm Re-extract/i }));

    await waitFor(() => {
      expect(reextractSpy).toHaveBeenCalledWith(EXTRACTED_DRAFT.id);
    });
    expect(
      screen.getByText(/Preserved 1 human-verified or corrected field/i)
    ).toBeInTheDocument();
    expect(extractSpy).toHaveBeenCalledTimes(2);
  }, 15000);

  it('allows reopening saved drafts and excludes referring extraction controls from receiving liaisons', async () => {
    authenticateAs(REFERRING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue(CONV_LIST);
    vi.spyOn(aiApi, 'fetchConversationDetail').mockResolvedValue(CONV_DETAIL);
    const listDraftsSpy = vi.spyOn(extractionApi, 'fetchReferralDrafts').mockResolvedValue({
      items: [
        {
          id: EXTRACTED_DRAFT.id,
          conversation_id: CONV_SUMMARY.id,
          referring_hospital_id: HOSP_UOG.id,
          referring_hospital: HOSP_UOG,
          destination_hospital_id: null,
          created_by_user_id: REFERRING_USER.id,
          extraction_status: 'HAS_CONFLICTS',
          urgency_level: 'URGENT',
          required_specialty_name: 'Cardiology',
          chief_complaint: 'Chest pain and shortness of breath',
          patient_age_group_or_age: '45 years',
          patient_sex: 'MALE',
          extracted_fields_count: 8,
          missing_fields_count: 26,
          needs_verification_count: 1,
          conflicting_fields_count: 1,
          is_validated: false,
          last_extracted_at: '2026-11-12T07:05:00Z',
          last_extracted_model: 'gpt-4o-mini',
          created_at: '2026-11-12T07:05:00Z',
          updated_at: '2026-11-12T07:05:00Z',
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
      has_more: false,
      selected_hospital: HOSP_UOG,
      active_assignments: CONV_LIST.active_assignments,
    });
    const detailDraftSpy = vi
      .spyOn(extractionApi, 'fetchReferralDraftDetail')
      .mockResolvedValue(EXTRACTED_DRAFT);

    const user = userEvent.setup();
    const view = renderRoute('/referring/assistant');

    await waitFor(() => {
      expect(screen.getByRole('tab', { name: /Saved Drafts/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('tab', { name: /Saved Drafts/i }));
    await waitFor(() => {
      expect(listDraftsSpy).toHaveBeenCalled();
      expect(screen.getByText('Chest pain and shortness of breath')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Open Draft/i }));
    await waitFor(() => {
      expect(detailDraftSpy).toHaveBeenCalledWith(EXTRACTED_DRAFT.id);
      expect(screen.getByRole('heading', { name: '1. Patient Information' })).toBeInTheDocument();
    });

    view.unmount();
    vi.restoreAllMocks();

    // Receiving Liaison assistant must NOT display referring extraction actions or tabs
    authenticateAs(RECEIVING_USER);
    vi.spyOn(aiApi, 'fetchConversations').mockResolvedValue({
      ...CONV_LIST,
      items: [],
      total: 0,
      selected_hospital: HOSP_TASH,
    });

    renderRoute('/receiving/assistant');
    await waitFor(() => {
      expect(screen.getByText('No Conversation Selected')).toBeInTheDocument();
    });
    expect(
      screen.queryByRole('button', { name: /Extract Referral Information/i })
    ).not.toBeInTheDocument();
    expect(screen.queryByRole('tab', { name: /Saved Drafts/i })).not.toBeInTheDocument();
  }, 15000);
});
