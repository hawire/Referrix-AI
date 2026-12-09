import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../api/auth';
import * as coordApi from '../api/coordination';
import * as liaisonApi from '../api/liaison';
import type { HospitalSummary, LiaisonAssignment, UserProfile } from '../types/auth';
import type {
  HospitalMatchResponse,
  NotificationListResponse,
  ReferralDetail,
  ReferralDocumentList,
} from '../types/coordination';
import type { ReferralDraftDetail } from '../types/extraction';
import { DraftWorkflowPanel } from '../components/coordination/DraftWorkflowPanel';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000030',
      exp: Math.floor(Date.now() / 1000) + expOffsetSeconds,
    })
  );
  return `${header}.${payload}.sig`;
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
  facility_level: 'Specialized Hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
};

const HOSP_FH: HospitalSummary = {
  id: '33333333-3333-3333-3333-333333333333',
  code: 'FH-CSH',
  name: 'Felege Hiwot Comprehensive Specialized Hospital',
  city: 'Bahir Dar',
  region: 'Amhara',
  facility_level: 'Comprehensive Specialized Hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
};

const ASSIGN_UOG_REF: LiaisonAssignment = {
  id: 'assign-uog',
  user_id: '00000000-0000-0000-0000-000000000030',
  hospital_id: HOSP_UOG.id,
  hospital: HOSP_UOG,
  department_id: null,
  department: null,
  liaison_role: 'REFERRING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-11-12T00:00:00Z',
};

const ASSIGN_TASH_REC: LiaisonAssignment = {
  id: 'assign-tash',
  user_id: '00000000-0000-0000-0000-000000000031',
  hospital_id: HOSP_TASH.id,
  hospital: HOSP_TASH,
  department_id: null,
  department: null,
  liaison_role: 'RECEIVING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-11-12T00:00:00Z',
};

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000030',
  email: 'ref.uog@referrix-health.org',
  full_name: 'Referring Coordinator',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [ASSIGN_UOG_REF],
};

const RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000031',
  email: 'recv.tash@referrix-health.org',
  full_name: 'Receiving Coordinator',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [ASSIGN_TASH_REC],
};

function makeEmptyNode() {
  return {
    value: null,
    source_message_sequences: [],
    source_quote: null,
    certainty: null,
    verification_status: 'MISSING' as const,
    original_ai_value: null,
    conflicting_values: [],
    conflict_note: null,
  };
}

function makeSampleDraft(): ReferralDraftDetail {
  const n = makeEmptyNode();
  return {
    id: 'draft-1',
    conversation_id: 'conv-1',
    referring_hospital_id: HOSP_UOG.id,
    referring_hospital: HOSP_UOG,
    destination_hospital_id: null,
    created_by_user_id: REFERRING_USER.id,
    required_specialty_id: 'spec-card',
    required_specialty_name: 'Cardiology',
    extraction_status: 'EXTRACTED',
    original_extracted_data: {},
    missing_fields: ['patient_identification.patient_full_name'],
    conflicting_fields: [],
    fields_requiring_verification: [],
    validation_errors: [],
    follow_up_questions: [],
    preserved_human_fields: [],
    is_validated: false,
    validated_at: null,
    last_extracted_at: '2026-11-12T02:00:00Z',
    last_extracted_model: 'gpt-4o-mini',
    created_at: '2026-11-12T02:00:00Z',
    updated_at: '2026-11-12T02:00:00Z',
    summary: {
      extracted_fields_count: 3,
      missing_fields_count: 33,
      needs_verification_count: 0,
      conflicting_fields_count: 0,
      human_verified_count: 0,
      human_corrected_count: 0,
    },
    advisory_notice: 'Review extracted clinical details carefully.',
    structured_data: {
      patient_identification: {
        patient_full_name: n,
        patient_id: n,
        age: { ...n, value: '52 years', verification_status: 'AI_EXTRACTED' },
        date_of_birth: n,
        sex: { ...n, value: 'MALE', verification_status: 'AI_EXTRACTED' },
        phone_number: n,
        address: n,
      },
      clinical_presentation: {
        chief_complaint: { ...n, value: 'Chest pain', verification_status: 'AI_EXTRACTED' },
        presenting_symptoms: n,
        symptom_duration: n,
        symptom_onset: n,
        relevant_medical_history: n,
        relevant_surgical_history: n,
        examination_findings: n,
        clinical_observations: n,
      },
      vital_signs: {
        blood_pressure: n,
        heart_rate: n,
        respiratory_rate: n,
        temperature: n,
        oxygen_saturation: n,
        weight: n,
        height: n,
      },
      investigations_and_treatment: {
        laboratory_results: n,
        imaging_results: n,
        other_investigations: n,
        current_medications: n,
        known_allergies: n,
        treatment_already_provided: n,
      },
      referral_details: {
        referral_reason: { ...n, value: 'Cardiology evaluation', verification_status: 'AI_EXTRACTED' },
        requested_specialty: { ...n, value: 'Cardiology', verification_status: 'AI_EXTRACTED' },
        requested_department: n,
        requested_service: n,
        urgency_level: { ...n, value: 'URGENT', verification_status: 'AI_EXTRACTED' },
        relevant_clinical_context: n,
        referring_hospital_id: { ...n, value: HOSP_UOG.id, verification_status: 'HUMAN_VERIFIED' },
        destination_hospital_id: n,
      },
    },
  };
}

const MATCH_RESULT: HospitalMatchResponse = {
  scoring_methodology: {
    specialty_and_department: 40,
    verified_resource_availability: 35,
    facility_capability_and_urgency: 15,
    geographic_suitability: 10,
  },
  required_specialty_name: 'Cardiology',
  urgency_level: 'URGENT',
  referring_hospital: HOSP_UOG,
  total_evaluated: 2,
  candidates: [
    {
      hospital: HOSP_TASH,
      availability_tier: 'RECOMMENDED_VERIFIED',
      match_score: 90,
      factor_breakdown: {
        specialty_department_score: 40,
        verified_resource_score: 35,
        capability_urgency_score: 13,
        geographic_suitability_score: 2,
        total_score: 90,
      },
      matching_specialties: ['Cardiology'],
      matching_departments: ['Adult Cardiology'],
      verified_resources: [
        {
          id: 'res-1',
          hospital_id: HOSP_TASH.id,
          department_id: 'dept-1',
          department_name: 'Adult Cardiology',
          specialty_id: 'spec-card',
          specialty_name: 'Cardiology',
          resource_type: 'ICU_BED',
          name: 'Cardiac ICU Beds',
          code: null,
          total_capacity: 12,
          available_capacity: 4,
          unit: 'beds',
          availability_status: 'AVAILABLE',
          verification_status: 'VERIFIED',
          is_verified: true,
          is_stale: false,
          is_demo_data: false,
          verified_by_user_id: RECEIVING_USER.id,
          verified_by_name: RECEIVING_USER.full_name,
          verified_at: '2026-11-12T03:00:00Z',
          verification_notes: null,
          is_active: true,
          created_at: '2026-11-12T03:00:00Z',
          updated_at: '2026-11-12T03:00:00Z',
        },
      ],
      unknown_or_unverified_resources: [],
      last_resource_updated_at: '2026-11-12T03:00:00Z',
      match_reasons: ["Active department(s) Adult Cardiology match requested specialty 'Cardiology'."],
      warnings: [],
      missing_information: [],
    },
    {
      hospital: HOSP_FH,
      availability_tier: 'UNVERIFIED_CAPACITY',
      match_score: 56,
      factor_breakdown: {
        specialty_department_score: 40,
        verified_resource_score: 0,
        capability_urgency_score: 10,
        geographic_suitability_score: 6,
        total_score: 56,
      },
      matching_specialties: ['Cardiology'],
      matching_departments: ['Heart Center'],
      verified_resources: [],
      unknown_or_unverified_resources: [],
      last_resource_updated_at: null,
      match_reasons: ["Active department(s) Heart Center match requested specialty 'Cardiology'."],
      warnings: ['Capacity is unverified (no resource inventory records).'],
      missing_information: ['Hospital has no registered resource capacity records.'],
    },
  ],
};

const REFERRAL_DETAIL_FIXTURE: ReferralDetail = {
  id: 'ref-1',
  referral_code: 'REF-20261112-ABC123',
  draft_id: 'draft-1',
  conversation_id: 'conv-1',
  referring_hospital: HOSP_UOG,
  current_receiving_hospital: HOSP_TASH,
  required_specialty_id: 'spec-card',
  required_specialty_name: 'Cardiology',
  status: 'REFERRAL_SUBMITTED',
  urgency_level: 'URGENT',
  patient_synthetic_ref: 'PAT-DRAFT1 (52 years, MALE)',
  clinical_summary: 'Chest pain needing cardiology care.',
  submitted_at: '2026-11-12T04:00:00Z',
  completed_at: null,
  created_by_user_id: REFERRING_USER.id,
  created_by_name: REFERRING_USER.full_name,
  structured_data: null,
  documents: [
    {
      id: 'doc-1',
      referral_id: 'ref-1',
      draft_id: 'draft-1',
      version: 1,
      source_draft_version: 1,
      document_type: 'CLINICAL_REFERRAL_PACKET',
      title: 'Referral Packet REF-20261112-ABC123 (v1)',
      content_format: 'PDF',
      checksum_sha256: 'abc',
      file_size_bytes: 2048,
      generated_by_user_id: REFERRING_USER.id,
      generated_by_name: REFERRING_USER.full_name,
      is_current: true,
      is_outdated: false,
      outdated_reason: null,
      reference_number: 'REF-20261112-ABC123',
      created_at: '2026-11-12T03:55:00Z',
      updated_at: '2026-11-12T03:55:00Z',
    },
  ],
  destination_attempts: [
    {
      id: 'att-1',
      referral_id: 'ref-1',
      receiving_hospital_id: HOSP_TASH.id,
      receiving_hospital_name: HOSP_TASH.name,
      receiving_hospital_code: HOSP_TASH.code,
      attempt_number: 1,
      status: 'SUBMITTED',
      match_score: 90,
      match_rationale: null,
      change_reason: null,
      is_active_attempt: true,
      submitted_at: '2026-11-12T04:00:00Z',
      decided_at: null,
      created_at: '2026-11-12T04:00:00Z',
    },
  ],
  responses: [],
  appointments: [],
  transfers: [],
  timeline: [],
  allowed_next_actions: ['mark_under_review', 'accept', 'reject', 'request_info'],
  created_at: '2026-11-12T04:00:00Z',
  updated_at: '2026-11-12T04:00:00Z',
};

describe('Phases 8-12 Frontend Workflows', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('generates PDF, warns on outdated doc, matches verified vs unknown hospitals, and confirms submission', async () => {
    const user = userEvent.setup();
    const initialDocs: ReferralDocumentList = {
      items: [],
      total: 0,
      current_draft_version: 1,
      has_current_document: false,
      is_current_outdated: false,
    };
    const generatedDocs: ReferralDocumentList = {
      items: [
        {
          id: 'doc-v1',
          referral_id: null,
          draft_id: 'draft-1',
          version: 1,
          source_draft_version: 1,
          document_type: 'CLINICAL_REFERRAL_PACKET',
          title: 'Referral Packet DRF-1 (v1)',
          content_format: 'PDF',
          checksum_sha256: 'deadbeef',
          file_size_bytes: 1800,
          generated_by_user_id: REFERRING_USER.id,
          generated_by_name: REFERRING_USER.full_name,
          is_current: true,
          is_outdated: true,
          outdated_reason: 'Draft updated',
          reference_number: 'DRF-1',
          created_at: '2026-11-12T02:05:00Z',
          updated_at: '2026-11-12T02:05:00Z',
        },
      ],
      total: 1,
      current_draft_version: 2,
      has_current_document: true,
      is_current_outdated: true,
    };

    vi.spyOn(coordApi, 'listDraftDocuments')
      .mockResolvedValueOnce(initialDocs)
      .mockResolvedValue(generatedDocs);
    vi.spyOn(coordApi, 'generateDraftDocument').mockResolvedValue(generatedDocs.items[0]);
    vi.spyOn(coordApi, 'matchHospitalsForReferral').mockResolvedValue(MATCH_RESULT);
    const selectSpy = vi.spyOn(coordApi, 'selectDraftDestination').mockResolvedValue(HOSP_TASH);
    const submitSpy = vi.spyOn(coordApi, 'submitReferral').mockResolvedValue(REFERRAL_DETAIL_FIXTURE);

    let draftState = makeSampleDraft();
    const { rerender } = render(
      <MemoryRouter>
        <DraftWorkflowPanel
          draft={draftState}
          onDraftUpdated={(next) => {
            draftState = next;
          }}
        />
      </MemoryRouter>
    );

    await user.click(screen.getByRole('button', { name: /Generate A4 PDF/i }));
    await waitFor(() => {
      expect(screen.getByText(/Outdated — draft updated/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Match Hospitals/i }));
    await waitFor(() => {
      expect(screen.getByText(/Tikur Anbessa Specialized Hospital/i)).toBeInTheDocument();
      expect(screen.getByText(/Verified Available/i)).toBeInTheDocument();
      expect(screen.getByText(/Capacity Unknown \/ Unverified/i)).toBeInTheDocument();
    });

    const selectBtns = screen.getAllByRole('button', { name: /Select Destination/i });
    await user.click(selectBtns[0]);
    await waitFor(() => {
      expect(selectSpy).toHaveBeenCalledWith('draft-1', HOSP_TASH.id);
    });

    rerender(
      <MemoryRouter>
        <DraftWorkflowPanel
          draft={{ ...draftState, destination_hospital_id: HOSP_TASH.id }}
          onDraftUpdated={(next) => {
            draftState = next;
          }}
        />
      </MemoryRouter>
    );

    await user.click(screen.getByRole('button', { name: /Confirm & Submit Referral/i }));
    await user.click(screen.getByRole('button', { name: /^Submit Referral$/i }));
    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          draft_id: 'draft-1',
          destination_hospital_id: HOSP_TASH.id,
          confirm_information: true,
        })
      );
    });
  });

  it('supports receiving referral review, resource inventory, and notifications inbox', async () => {
    const user = userEvent.setup();
    window.localStorage.setItem('referrix_access_token', createFakeJwt(3600));
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(RECEIVING_USER);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue(REFERRAL_DETAIL_FIXTURE);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    const acceptSpy = vi.spyOn(coordApi, 'recordReceivingDecision').mockResolvedValue({
      ...REFERRAL_DETAIL_FIXTURE,
      status: 'ACCEPTED',
      allowed_next_actions: ['manage_appointments'],
    });
    const notifPayload: NotificationListResponse = {
      items: [
        {
          id: 'n-1',
          recipient_user_id: null,
          hospital_id: HOSP_TASH.id,
          hospital_code: 'TASH',
          referral_id: 'ref-1',
          notification_type: 'REFERRAL_SUBMITTED',
          title: 'New incoming referral REF-20261112-ABC123',
          message: 'Incoming URGENT referral REF-20261112-ABC123 from UOG-CSH.',
          is_read: false,
          read_at: null,
          created_at: '2026-11-12T04:00:00Z',
        },
      ],
      total: 1,
      unread_count: 1,
      channels: [
        { channel: 'in_app', configured: true, delivered: true, status: 'active', detail: 'Active' },
        {
          channel: 'ethio_telecom_sms',
          configured: false,
          delivered: false,
          status: 'disabled',
          detail: 'Disabled',
        },
      ],
    };
    vi.spyOn(coordApi, 'listNotifications').mockResolvedValue(notifPayload);
    const markSpy = vi
      .spyOn(coordApi, 'markNotificationRead')
      .mockResolvedValue({ ...notifPayload.items[0], is_read: true });
    vi.spyOn(liaisonApi, 'fetchReceivingDashboard').mockResolvedValue({
      dashboard_role: 'RECEIVING',
      liaison: RECEIVING_USER,
      selected_hospital: HOSP_TASH,
      active_assignments: [ASSIGN_TASH_REC],
      stats: {
        total_incoming_referrals: 1,
        pending_incoming_referrals: 1,
        accepted_referrals: 0,
        rejected_referrals: 0,
        completed_referrals: 0,
        cancelled_referrals: 0,
      },
      status_distribution: [],
      recent_activity: [],
      referral_data_available: true,
      availability_notice: null,
    });
    vi.spyOn(coordApi, 'listHospitalResources').mockResolvedValue([]);

    render(
      <MemoryRouter initialEntries={['/referrals/ref-1']}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText('REF-20261112-ABC123')).toBeInTheDocument();
    });
    await user.click(screen.getByRole('button', { name: /Accept Referral/i }));
    await waitFor(() => {
      expect(acceptSpy).toHaveBeenCalledWith('ref-1', { decision: 'ACCEPTED', reason: undefined });
      expect(screen.getByText('Accepted')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('link', { name: /Notifications/i }));
    await waitFor(() => {
      expect(screen.getByText(/New incoming referral REF-20261112-ABC123/i)).toBeInTheDocument();
      expect(screen.getByText(/ethio_telecom_sms/i)).toBeInTheDocument();
    });
    await user.click(screen.getByRole('button', { name: /Mark Read/i }));
    await waitFor(() => {
      expect(markSpy).toHaveBeenCalledWith('n-1');
    });
  });
});
