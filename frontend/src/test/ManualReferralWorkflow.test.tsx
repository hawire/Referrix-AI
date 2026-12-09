import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../api/auth';
import * as coordinationApi from '../api/coordination';
import * as liaisonApi from '../api/liaison';
import * as manualReferralsApi from '../api/manualReferrals';
import type { HospitalSummary, LiaisonAssignment, UserProfile } from '../types/auth';
import type { HospitalMatchResponse, ReferralDetail } from '../types/coordination';
import type { ReferralDraftDetail, StructuredReferralData } from '../types/extraction';
import type { ReferringDashboardResponse } from '../types/liaison';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000010',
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
  facility_level: 'Specialized Hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
};

const ASSIGN_UOG: LiaisonAssignment = {
  id: 'aaaa1111-1111-1111-1111-111111111111',
  user_id: '00000000-0000-0000-0000-000000000010',
  hospital_id: HOSP_UOG.id,
  department_id: null,
  liaison_role: 'REFERRING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-11-12T00:00:00Z',
  hospital: HOSP_UOG,
  department: null,
};

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000010',
  email: 'abebe.ref@uog.org',
  full_name: 'Dr. Abebe Referring',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [ASSIGN_UOG],
};

function makeEmptyStructuredData(): StructuredReferralData {
  const empty = {
    value: null,
    source_message_sequences: [],
    source_quote: null,
    certainty: null,
    verification_status: 'MISSING' as const,
    original_ai_value: null,
    conflicting_values: [],
    conflict_note: null,
  };
  return {
    patient_identification: {
      patient_full_name: { ...empty, value: 'Solomon Girma', verification_status: 'HUMAN_VERIFIED' },
      patient_id: { ...empty },
      age: { ...empty, value: '58 years', verification_status: 'HUMAN_VERIFIED' },
      date_of_birth: { ...empty },
      sex: { ...empty, value: 'MALE', verification_status: 'HUMAN_VERIFIED' },
      phone_number: { ...empty },
      address: { ...empty },
    },
    clinical_presentation: {
      chief_complaint: { ...empty, value: 'Acute chest pain', verification_status: 'HUMAN_VERIFIED' },
      presenting_symptoms: { ...empty },
      symptom_duration: { ...empty },
      symptom_onset: { ...empty },
      relevant_medical_history: { ...empty },
      relevant_surgical_history: { ...empty },
      examination_findings: { ...empty },
      clinical_observations: { ...empty },
      working_diagnosis: { ...empty },
    },
    vital_signs: {
      blood_pressure: { ...empty },
      heart_rate: { ...empty },
      respiratory_rate: { ...empty },
      temperature: { ...empty },
      oxygen_saturation: { ...empty },
      weight: { ...empty },
      height: { ...empty },
    },
    investigations_and_treatment: {
      laboratory_results: { ...empty },
      imaging_results: { ...empty },
      other_investigations: { ...empty },
      current_medications: { ...empty },
      known_allergies: { ...empty },
      treatment_already_provided: { ...empty },
    },
    referral_details: {
      referral_reason: { ...empty, value: 'Needs cardiology ICU', verification_status: 'HUMAN_VERIFIED' },
      requested_specialty: { ...empty, value: 'Cardiology', verification_status: 'HUMAN_VERIFIED' },
      requested_department: { ...empty },
      requested_service: { ...empty },
      referring_hospital_id: { ...empty, value: HOSP_UOG.id, verification_status: 'HUMAN_VERIFIED' },
      destination_hospital_id: { ...empty },
      urgency_level: { ...empty, value: 'URGENT', verification_status: 'HUMAN_VERIFIED' },
      relevant_clinical_context: { ...empty },
      referring_clinician: { ...empty },
      required_procedures: { ...empty },
      required_equipment: { ...empty },
    },
  };
}

function makeManualDraft(destId: string | null = null): ReferralDraftDetail {
  return {
    id: 'dddd1111-1111-1111-1111-111111111111',
    conversation_id: null,
    referring_hospital_id: HOSP_UOG.id,
    referring_hospital: HOSP_UOG,
    destination_hospital_id: destId,
    created_by_user_id: REFERRING_USER.id,
    required_specialty_id: 'spec-card',
    required_specialty_name: 'Cardiology',
    extraction_status: 'HUMAN_VERIFIED',
    structured_data: makeEmptyStructuredData(),
    original_extracted_data: {},
    missing_fields: [],
    conflicting_fields: [],
    fields_requiring_verification: [],
    validation_errors: [],
    follow_up_questions: [],
    summary: {
      extracted_fields_count: 6,
      missing_fields_count: 0,
      needs_verification_count: 0,
      conflicting_fields_count: 0,
      human_verified_count: 6,
      human_corrected_count: 0,
    },
    preserved_human_fields: [],
    is_validated: true,
    validated_at: '2026-11-12T13:00:00Z',
    last_extracted_at: null,
    last_extracted_model: null,
    created_at: '2026-11-12T13:00:00Z',
    updated_at: '2026-11-12T13:00:00Z',
    advisory_notice: 'Manual referral draft.',
  };
}

function renderAt(route: string) {
  window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
  vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(REFERRING_USER);
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('Manual Referral Creation & Optional AI Document Upload', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('displays Create Referral alongside optional AI option on Referring Dashboard', async () => {
    const dashPayload: ReferringDashboardResponse = {
      dashboard_role: 'REFERRING',
      liaison: REFERRING_USER,
      selected_hospital: HOSP_UOG,
      active_assignments: [ASSIGN_UOG],
      stats: {
        total_referrals: 0,
        pending_referrals: 0,
        accepted_referrals: 0,
        rejected_referrals: 0,
        completed_referrals: 0,
        cancelled_referrals: 0,
      },
      status_distribution: [],
      recent_activity: [],
      referral_data_available: false,
      availability_notice: null,
    };
    vi.spyOn(liaisonApi, 'fetchReferringDashboard').mockResolvedValue(dashPayload);

    renderAt('/referring');

    await waitFor(() => {
      expect(screen.getByText('Start a Patient Referral')).toBeInTheDocument();
    });
    expect(screen.getAllByRole('link', { name: /Create Referral/i }).length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByRole('link', { name: /Create Referral with AI Assistant \(Optional\)/i })
    ).toBeInTheDocument();
  });

  it('creates, matches hospitals, reviews, and submits a manual referral without AI', async () => {
    vi.spyOn(manualReferralsApi, 'fetchActiveReferralSpecialties').mockResolvedValue([
      { id: 'spec-card', code: 'CARD', name: 'Cardiology', category: 'Internal', is_active: true },
    ]);
    const createSpy = vi
      .spyOn(manualReferralsApi, 'createManualReferralDraft')
      .mockResolvedValue(makeManualDraft(null));
    const updateSpy = vi
      .spyOn(manualReferralsApi, 'updateManualReferralDraft')
      .mockResolvedValue(makeManualDraft(HOSP_TASH.id));
    vi.spyOn(coordinationApi, 'listDraftDocuments').mockResolvedValue({
      items: [],
      total: 0,
      current_draft_version: 1,
      has_current_document: false,
      is_current_outdated: false,
    });

    const matchResponse: HospitalMatchResponse = {
      scoring_methodology: {
        specialty_and_department: 40,
        verified_resource_availability: 35,
        facility_capability_and_urgency: 15,
        geographic_suitability: 10,
      },
      required_specialty_name: 'Cardiology',
      urgency_level: 'URGENT',
      referring_hospital: HOSP_UOG,
      total_evaluated: 1,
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
          verified_resources: [],
          unknown_or_unverified_resources: [],
          last_resource_updated_at: '2026-11-12T12:00:00Z',
          match_reasons: ['Verified Cardiology ICU unit available.'],
          warnings: [],
          missing_information: [],
        },
      ],
    };
    const matchSpy = vi
      .spyOn(coordinationApi, 'matchHospitalsForReferral')
      .mockResolvedValue(matchResponse);
    const selectDestSpy = vi
      .spyOn(coordinationApi, 'selectDraftDestination')
      .mockResolvedValue(HOSP_TASH);
    const mockSubmittedDetail: ReferralDetail = {
      id: 'ref-manual-001',
      referral_code: 'REF-20261112-MANUAL1',
      draft_id: 'dddd1111-1111-1111-1111-111111111111',
      conversation_id: null,
      referring_hospital: HOSP_UOG,
      current_receiving_hospital: HOSP_TASH,
      created_by_user_id: REFERRING_USER.id,
      created_by_name: REFERRING_USER.full_name,
      required_specialty_id: 'spec-card',
      required_specialty_name: 'Cardiology',
      status: 'REFERRAL_SUBMITTED',
      urgency_level: 'URGENT',
      patient_synthetic_ref: 'Solomon Girma',
      clinical_summary: 'Acute chest pain',
      submitted_at: '2026-11-12T13:10:00Z',
      completed_at: null,
      created_at: '2026-11-12T13:10:00Z',
      updated_at: '2026-11-12T13:10:00Z',
      structured_data: makeEmptyStructuredData(),
      documents: [],
      destination_attempts: [],
      responses: [],
      appointments: [],
      transfers: [],
      timeline: [],
      allowed_next_actions: [],
    };
    const submitSpy = vi.spyOn(coordinationApi, 'submitReferral').mockResolvedValue(mockSubmittedDetail);
    vi.spyOn(coordinationApi, 'getReferralDetail').mockResolvedValue(mockSubmittedDetail);

    const user = userEvent.setup();
    renderAt('/referring/create');

    await waitFor(() => {
      expect(screen.getByText('Create Patient Referral')).toBeInTheDocument();
    });

    await user.type(screen.getByLabelText(/Patient Full Name/i), 'Solomon Girma');
    await user.type(screen.getByLabelText(/Presenting Complaint/i), 'Acute chest pain');
    await user.selectOptions(screen.getByLabelText(/Required Medical Specialty/i), 'Cardiology');
    await user.type(screen.getByLabelText(/Referral Reason/i), 'Needs cardiology ICU');

    await user.click(screen.getByRole('button', { name: /Find Suitable Hospitals/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(1);
      expect(matchSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText('Tikur Anbessa Specialized Hospital')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Select Destination/i }));
    await waitFor(() => {
      expect(selectDestSpy).toHaveBeenCalledWith('dddd1111-1111-1111-1111-111111111111', HOSP_TASH.id);
    });

    await user.click(screen.getByRole('button', { name: /Review Referral/i }));
    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalled();
      expect(screen.getByText('Review Referral Before Submission')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('checkbox'));
    await user.click(screen.getByRole('button', { name: /Confirm & Submit Referral/i }));

    await waitFor(() => {
      expect(submitSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          draft_id: 'dddd1111-1111-1111-1111-111111111111',
          destination_hospital_id: HOSP_TASH.id,
          confirm_information: true,
        })
      );
    });
  });

  it('keeps manual form working cleanly if optional AI document upload fails', async () => {
    vi.spyOn(manualReferralsApi, 'fetchActiveReferralSpecialties').mockResolvedValue([]);
    vi.spyOn(manualReferralsApi, 'extractDocumentIntoReferralDraft').mockRejectedValue(
      new Error('OpenAI quota exhausted')
    );

    const user = userEvent.setup();
    renderAt('/referring/create');

    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Upload Referral Paper/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Upload Referral Paper/i }));
    const file = new File(['Referral letter clinical text'], 'note.txt', { type: 'text/plain' });
    await user.upload(screen.getByLabelText(/Upload referral clinical document/i), file);
    await user.click(screen.getByRole('button', { name: /Extract Document & Pre-Fill Form/i }));

    await waitFor(() => {
      expect(screen.getByText(/Manual referral creation remains fully available/i)).toBeInTheDocument();
    });
    expect(screen.getByLabelText(/Patient Full Name/i)).toBeEnabled();
    expect(screen.getByRole('button', { name: /Save Draft/i })).toBeEnabled();
  });
});
