import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as authApi from '../api/auth';
import * as coordApi from '../api/coordination';
import type { HospitalSummary, LiaisonAssignment, UserProfile } from '../types/auth';
import type { ReferralDetail, ReferralListResponse } from '../types/coordination';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000080',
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
  id: 'aaaa1111-1111-1111-1111-111111111180',
  user_id: '00000000-0000-0000-0000-000000000080',
  hospital_id: HOSP_UOG.id,
  department_id: null,
  liaison_role: 'REFERRING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-12-17T08:00:00Z',
  hospital: HOSP_UOG,
  department: null,
};

const ASSIGN_TASH: LiaisonAssignment = {
  id: 'aaaa2222-2222-2222-2222-222222222280',
  user_id: '00000000-0000-0000-0000-000000000080',
  hospital_id: HOSP_TASH.id,
  department_id: null,
  liaison_role: 'RECEIVING',
  is_primary: false,
  is_active: true,
  assigned_at: '2026-12-17T08:00:00Z',
  hospital: HOSP_TASH,
  department: null,
};

const LEGACY_REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000080',
  email: 'dual.ref@uog-health.org',
  full_name: 'Dr. Dawit Dual Liaison',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-12-17T08:00:00Z',
  created_at: '2026-12-17T08:00:00Z',
  liaison_assignments: [ASSIGN_UOG],
};

const LEGACY_RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000081',
  email: 'dual.rec@uog-health.org',
  full_name: 'Mekdes Dual Liaison',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_UOG.id,
  primary_hospital: HOSP_UOG,
  is_active: true,
  last_login_at: '2026-12-17T08:00:00Z',
  created_at: '2026-12-17T08:00:00Z',
  liaison_assignments: [
    { ...ASSIGN_UOG, user_id: '00000000-0000-0000-0000-000000000081', liaison_role: 'RECEIVING' },
  ],
};

const BASE_DETAIL: ReferralDetail = {
  id: 'ref-dual-1',
  referral_code: 'REF-20261217-DUAL01',
  draft_id: null,
  conversation_id: null,
  referring_hospital: HOSP_TASH,
  current_receiving_hospital: HOSP_UOG,
  required_specialty_id: 'spec-card',
  required_specialty_name: 'Cardiology',
  status: 'REFERRAL_SUBMITTED',
  urgency_level: 'URGENT',
  patient_synthetic_ref: 'SYN-DUAL-01',
  clinical_summary: 'Chest pain requiring cardiology bed.',
  submitted_at: '2026-12-17T09:00:00Z',
  completed_at: null,
  created_by_user_id: 'other-user-id',
  created_by_name: 'Other Clinician',
  structured_data: null,
  documents: [],
  destination_attempts: [],
  responses: [],
  appointments: [],
  transfers: [],
  timeline: [],
  allowed_next_actions: ['mark_under_review', 'accept', 'reject', 'request_info'],
  created_at: '2026-12-17T09:00:00Z',
  updated_at: '2026-12-17T09:00:00Z',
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

describe('Phase 2: Unified Dual-Capability Liaison Navigation, Scope, & Direction Actions', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('passes explicit REFERRING and RECEIVING scope parameters when loading referrals queues', async () => {
    const emptyList: ReferralListResponse = {
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
      has_more: false,
      selected_hospital: HOSP_UOG,
      active_assignments: [ASSIGN_UOG],
      role_scope: 'REFERRING',
    };
    const listSpy = vi.spyOn(coordApi, 'listReferrals').mockResolvedValue(emptyList);

    // Legacy REFERRING_LIAISON loads Incoming Referrals with explicit scope=RECEIVING
    authenticateAs(LEGACY_REFERRING_USER);
    const incomingView = renderRoute('/receiving/referrals');
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(expect.objectContaining({ scope: 'RECEIVING' }));
    });
    expect(screen.getByRole('heading', { name: 'Incoming Referrals' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Create Referral/i })).toBeInTheDocument();
    incomingView.unmount();

    listSpy.mockClear();

    // Legacy RECEIVING_LIAISON loads Outgoing Referrals with explicit scope=REFERRING
    authenticateAs(LEGACY_RECEIVING_USER);
    renderRoute('/referring/referrals');
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(expect.objectContaining({ scope: 'REFERRING' }));
    });
    expect(screen.getByRole('heading', { name: 'Outgoing Referrals' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Hospital Resources/i })).toBeInTheDocument();
  });

  it('renders receiving actions for a legacy REFERRING_LIAISON on incoming referrals and hides accept on self-created referrals', async () => {
    authenticateAs(LEGACY_REFERRING_USER);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue(BASE_DETAIL);

    const view = renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText('Receiving Hospital Decision')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Accept Referral/i })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Back to Incoming Referrals/i })).toHaveAttribute(
      'href',
      '/receiving/referrals'
    );
    view.unmount();
    vi.restoreAllMocks();

    // Self-created referral with multi-hospital assignment: backend omits all receiving actions
    // and frontend renders clear separation-of-duties notice while preserving referring actions
    const multiHospitalUser: UserProfile = {
      ...LEGACY_REFERRING_USER,
      liaison_assignments: [ASSIGN_UOG, ASSIGN_TASH],
    };
    authenticateAs(multiHospitalUser);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue({
      ...BASE_DETAIL,
      created_by_user_id: multiHospitalUser.id,
      allowed_next_actions: ['reroute', 'cancel'],
    });

    const selfView = renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText(/Self-review restriction:/i)).toBeInTheDocument();
    });
    expect(screen.queryByText('Receiving Hospital Decision')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mark Under Review/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Accept Referral/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Request Additional Info/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Reject Referral/i })).not.toBeInTheDocument();
    expect(screen.getByText('Referring Coordination Actions')).toBeInTheDocument();
    selfView.unmount();
    vi.restoreAllMocks();

    // Even if receiving actions were present in payload on a self-created transfer-stage referral,
    // frontend blocks all receiving-side buttons while keeping referring-side dispatch visible
    authenticateAs(multiHospitalUser);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue({
      ...BASE_DETAIL,
      status: 'TRANSFER_COORDINATED',
      created_by_user_id: multiHospitalUser.id,
      appointments: [
        {
          id: 'appt-self-1',
          referral_id: 'ref-dual-1',
          hospital_id: HOSP_UOG.id,
          hospital_name: HOSP_UOG.name,
          hospital_code: HOSP_UOG.code,
          department_id: null,
          department_name: null,
          confirmed_by_user_id: null,
          confirmed_by_name: null,
          scheduled_start: '2026-12-18T10:00:00Z',
          scheduled_end: null,
          location_details: 'Cardiology Ward',
          attending_clinician: 'Dr. Tesfaye',
          status: 'SCHEDULED',
          notes: null,
          created_at: '2026-12-17T09:10:00Z',
          updated_at: '2026-12-17T09:10:00Z',
        },
      ],
      transfers: [
        {
          id: 'tr-self-1',
          referral_id: 'ref-dual-1',
          from_hospital_id: HOSP_TASH.id,
          from_hospital_code: HOSP_TASH.code,
          from_hospital_name: HOSP_TASH.name,
          to_hospital_id: HOSP_UOG.id,
          to_hospital_code: HOSP_UOG.code,
          to_hospital_name: HOSP_UOG.name,
          coordinated_by_user_id: multiHospitalUser.id,
          coordinated_by_name: multiHospitalUser.full_name,
          handover_received_by_user_id: null,
          handover_received_by_name: null,
          transport_mode: 'ALS Ambulance',
          escort_details: null,
          status: 'DISPATCHED',
          departed_at: '2026-12-17T09:20:00Z',
          arrived_at: null,
          handover_completed_at: null,
          handover_notes: null,
          created_at: '2026-12-17T09:15:00Z',
          updated_at: '2026-12-17T09:20:00Z',
        },
      ],
      allowed_next_actions: ['manage_appointments', 'update_transfer', 'cancel'],
    });

    renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText(/Self-review restriction:/i)).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Mark In Transit/i })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Confirm$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mark Completed/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Confirm Arrival/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Complete Handover/i })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Start Date & Time/i)).not.toBeInTheDocument();
  });

  it('renders referring actions for a legacy RECEIVING_LIAISON on outgoing referrals', async () => {
    authenticateAs(LEGACY_RECEIVING_USER);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue({
      ...BASE_DETAIL,
      referring_hospital: HOSP_UOG,
      current_receiving_hospital: HOSP_TASH,
      status: 'ADDITIONAL_INFO_REQUESTED',
      created_by_user_id: LEGACY_RECEIVING_USER.id,
      allowed_next_actions: ['provide_info', 'reroute', 'cancel'],
    });

    renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText('Referring Coordination Actions')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Send Clarification/i })).toBeInTheDocument();
    expect(screen.queryByText('Receiving Hospital Decision')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Back to Outgoing Referrals/i })).toHaveAttribute(
      'href',
      '/referring/referrals'
    );
  });

  it('strictly aligns action visibility with allowed_next_actions and blocks primary_hospital_id fallback spoofing', async () => {
    const coordinationFixture: ReferralDetail = {
      ...BASE_DETAIL,
      status: 'TRANSFER_COORDINATED',
      appointments: [
        {
          id: 'appt-1',
          referral_id: 'ref-dual-1',
          hospital_id: HOSP_UOG.id,
          hospital_name: HOSP_UOG.name,
          hospital_code: HOSP_UOG.code,
          department_id: null,
          department_name: null,
          confirmed_by_user_id: null,
          confirmed_by_name: null,
          scheduled_start: '2026-12-18T10:00:00Z',
          scheduled_end: null,
          location_details: 'Cardiology Ward',
          attending_clinician: 'Dr. Tesfaye',
          status: 'SCHEDULED',
          notes: null,
          created_at: '2026-12-17T09:10:00Z',
          updated_at: '2026-12-17T09:10:00Z',
        },
      ],
      transfers: [
        {
          id: 'tr-1',
          referral_id: 'ref-dual-1',
          from_hospital_id: HOSP_TASH.id,
          from_hospital_code: HOSP_TASH.code,
          from_hospital_name: HOSP_TASH.name,
          to_hospital_id: HOSP_UOG.id,
          to_hospital_code: HOSP_UOG.code,
          to_hospital_name: HOSP_UOG.name,
          coordinated_by_user_id: 'other-user-id',
          coordinated_by_name: 'Other Liaison',
          handover_received_by_user_id: null,
          handover_received_by_name: null,
          transport_mode: 'ALS Ambulance',
          escort_details: null,
          status: 'IN_TRANSIT',
          departed_at: '2026-12-17T09:20:00Z',
          arrived_at: null,
          handover_completed_at: null,
          handover_notes: null,
          created_at: '2026-12-17T09:15:00Z',
          updated_at: '2026-12-17T09:20:00Z',
        },
      ],
      allowed_next_actions: [],
    };

    // 1. Even with active UOG assignment, empty allowed_next_actions hides ALL mutation buttons
    authenticateAs(LEGACY_REFERRING_USER);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue(coordinationFixture);

    const view1 = renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText('REF-20261217-DUAL01')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /^Confirm$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mark Completed/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Confirm Arrival/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Complete Handover/i })).not.toBeInTheDocument();
    view1.unmount();
    vi.restoreAllMocks();

    // 2. Inactive assignment or unassigned user with primary_hospital_id set to HOSP_UOG
    // MUST NOT inherit receiving-side UI permissions via primary_hospital_id fallback
    const inactivePrimaryUser: UserProfile = {
      ...LEGACY_REFERRING_USER,
      primary_hospital_id: HOSP_UOG.id,
      primary_hospital: HOSP_UOG,
      liaison_assignments: [{ ...ASSIGN_UOG, is_active: false }],
    };
    authenticateAs(inactivePrimaryUser);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue({
      ...coordinationFixture,
      created_by_user_id: inactivePrimaryUser.id,
      allowed_next_actions: ['manage_appointments', 'update_transfer'],
    });

    const view2 = renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByText('REF-20261217-DUAL01')).toBeInTheDocument();
    });
    expect(screen.queryByRole('button', { name: /^Confirm$/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Mark Completed/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Confirm Arrival/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Complete Handover/i })).not.toBeInTheDocument();
    expect(screen.queryByText(/Self-review restriction:/i)).not.toBeInTheDocument();
    view2.unmount();
    vi.restoreAllMocks();

    // 3. Active UOG assignment + backend allowed_next_actions shows exact receiving actions
    authenticateAs(LEGACY_REFERRING_USER);
    vi.spyOn(coordApi, 'listScopedHospitalDepartments').mockResolvedValue([]);
    vi.spyOn(coordApi, 'getReferralDetail').mockResolvedValue({
      ...coordinationFixture,
      allowed_next_actions: ['manage_appointments', 'update_transfer'],
    });

    renderRoute('/referrals/ref-dual-1');
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Confirm Arrival/i })).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /^Confirm$/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Mark Completed/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Complete Handover/i })).toBeInTheDocument();
  });
});
