import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as adminApi from '../api/admin';
import * as authApi from '../api/auth';
import * as liaisonApi from '../api/liaison';
import type { HospitalSummary, LiaisonAssignment, UserProfile } from '../types/auth';
import type {
  ReceivingDashboardResponse,
  ReferringDashboardResponse,
} from '../types/liaison';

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

const ASSIGN_TASH: LiaisonAssignment = {
  id: 'aaaa1111-1111-1111-1111-111111111111',
  user_id: '00000000-0000-0000-0000-000000000010',
  hospital_id: HOSP_TASH.id,
  department_id: null,
  liaison_role: 'REFERRING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-11-12T00:00:00Z',
  hospital: HOSP_TASH,
  department: null,
};

const ASSIGN_UOG: LiaisonAssignment = {
  id: 'aaaa2222-2222-2222-2222-222222222222',
  user_id: '00000000-0000-0000-0000-000000000010',
  hospital_id: HOSP_UOG.id,
  department_id: null,
  liaison_role: 'REFERRING',
  is_primary: false,
  is_active: true,
  assigned_at: '2026-11-12T01:00:00Z',
  hospital: HOSP_UOG,
  department: null,
};

const ASSIGN_FH_REC: LiaisonAssignment = {
  id: 'aaaa3333-3333-3333-3333-333333333333',
  user_id: '00000000-0000-0000-0000-000000000020',
  hospital_id: HOSP_FH.id,
  department_id: null,
  liaison_role: 'RECEIVING',
  is_primary: true,
  is_active: true,
  assigned_at: '2026-11-12T00:00:00Z',
  hospital: HOSP_FH,
  department: null,
};

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000010',
  email: 'abebe.ref@tash-health.org',
  full_name: 'Dr. Abebe Referring',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [ASSIGN_TASH, ASSIGN_UOG],
};

const RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000020',
  email: 'selam.rec@fh-health.org',
  full_name: 'Selamawit Receiving',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: HOSP_FH.id,
  primary_hospital: HOSP_FH,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [ASSIGN_FH_REC],
};

const SUPER_ADMIN_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000001',
  email: 'admin@referrix-health.org',
  full_name: 'Network Super Admin',
  role: 'SUPER_ADMIN',
  phone: null,
  primary_hospital_id: null,
  primary_hospital: null,
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [],
};

const REFERRING_TASH_PAYLOAD: ReferringDashboardResponse = {
  dashboard_role: 'REFERRING',
  liaison: REFERRING_USER,
  selected_hospital: HOSP_TASH,
  active_assignments: [ASSIGN_TASH, ASSIGN_UOG],
  stats: {
    total_referrals: 8,
    pending_referrals: 3,
    accepted_referrals: 2,
    rejected_referrals: 1,
    completed_referrals: 2,
    cancelled_referrals: 0,
  },
  status_distribution: [
    { status: 'REFERRAL_SUBMITTED', label: 'Submitted', count: 3 },
    { status: 'ACCEPTED', label: 'Accepted', count: 2 },
    { status: 'COMPLETED', label: 'Completed', count: 2 },
    { status: 'REJECTED', label: 'Rejected', count: 1 },
  ],
  recent_activity: [
    {
      id: 'ref-1',
      referral_code: 'REF-TASH-901',
      status: 'REFERRAL_SUBMITTED',
      urgency_level: 'EMERGENCY',
      counterpart_hospital: HOSP_FH,
      required_specialty_name: 'Cardiology',
      submitted_at: '2026-11-12T05:00:00Z',
      completed_at: null,
      created_at: '2026-11-12T04:50:00Z',
      updated_at: '2026-11-12T05:00:00Z',
      is_demo_data: false,
    },
  ],
  referral_data_available: true,
  availability_notice: null,
};

const REFERRING_UOG_EMPTY_PAYLOAD: ReferringDashboardResponse = {
  dashboard_role: 'REFERRING',
  liaison: REFERRING_USER,
  selected_hospital: HOSP_UOG,
  active_assignments: [ASSIGN_TASH, ASSIGN_UOG],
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
  availability_notice:
    'No referrals have been initiated from University of Gondar Comprehensive Specialized Hospital yet.',
};

const RECEIVING_FH_PAYLOAD: ReceivingDashboardResponse = {
  dashboard_role: 'RECEIVING',
  liaison: RECEIVING_USER,
  selected_hospital: HOSP_FH,
  active_assignments: [ASSIGN_FH_REC],
  stats: {
    total_incoming_referrals: 5,
    pending_incoming_referrals: 2,
    accepted_referrals: 1,
    rejected_referrals: 1,
    completed_referrals: 1,
    cancelled_referrals: 0,
  },
  status_distribution: [
    { status: 'RECEIVING_HOSPITAL_REVIEW', label: 'Under Review', count: 2 },
    { status: 'ACCEPTED', label: 'Accepted', count: 1 },
    { status: 'REJECTED', label: 'Rejected', count: 1 },
    { status: 'COMPLETED', label: 'Completed', count: 1 },
  ],
  recent_activity: [
    {
      id: 'ref-2',
      referral_code: 'REF-INC-402',
      status: 'RECEIVING_HOSPITAL_REVIEW',
      urgency_level: 'URGENT',
      counterpart_hospital: HOSP_TASH,
      required_specialty_name: 'Neurosurgery',
      submitted_at: '2026-11-12T05:30:00Z',
      completed_at: null,
      created_at: '2026-11-12T05:25:00Z',
      updated_at: '2026-11-12T05:30:00Z',
      is_demo_data: false,
    },
  ],
  referral_data_available: true,
  availability_notice: null,
};

function authenticateAs(profile: UserProfile) {
  window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
  vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(profile);
}

function renderRoute(initialRoute: string) {
  return render(
    <MemoryRouter initialEntries={[initialRoute]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('Phase 5: Referring & Receiving Liaison Dashboards', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('renders Referring dashboard loading state, statistics, activity, and switches hospitals', async () => {
    authenticateAs(REFERRING_USER);

    let resolveInitial!: (value: ReferringDashboardResponse) => void;
    const initialPromise = new Promise<ReferringDashboardResponse>((resolve) => {
      resolveInitial = resolve;
    });

    const dashSpy = vi
      .spyOn(liaisonApi, 'fetchReferringDashboard')
      .mockReturnValueOnce(initialPromise)
      .mockResolvedValueOnce(REFERRING_UOG_EMPTY_PAYLOAD);

    const user = userEvent.setup();
    renderRoute('/referring');

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(
        /Loading referring hospital dashboard metrics/i
      );
    });

    resolveInitial(REFERRING_TASH_PAYLOAD);

    await waitFor(() => {
      expect(screen.getByText('Referring Hospital Dashboard')).toBeInTheDocument();
    });
    expect(screen.getAllByText('Dr. Abebe Referring').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('REF-TASH-901')).toBeInTheDocument();
    expect(screen.getByText('Total Referrals')).toBeInTheDocument();
    expect(screen.getByText('8')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /View Platform Health/i })).toHaveAttribute(
      'href',
      '/health'
    );

    // Switch active hospital scope from TASH (primary) to UOG-CSH (secondary active assignment)
    await user.selectOptions(screen.getByLabelText(/Active Hospital Scope/i), HOSP_UOG.id);

    await waitFor(() => {
      expect(dashSpy).toHaveBeenCalledWith({ hospital_id: HOSP_UOG.id });
    });
    await waitFor(() => {
      expect(
        screen.getByText(/No referrals have been initiated from University of Gondar/i)
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText(/No outgoing referral status data is available for this hospital yet/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText(/No outgoing referral activity has been recorded for this hospital yet/i)
    ).toBeInTheDocument();
  });

  it('renders Receiving dashboard statistics, incoming overview, and recent activity', async () => {
    authenticateAs(RECEIVING_USER);
    vi.spyOn(liaisonApi, 'fetchReceivingDashboard').mockResolvedValue(RECEIVING_FH_PAYLOAD);

    renderRoute('/receiving');

    await waitFor(() => {
      expect(screen.getByText('Receiving Hospital Dashboard')).toBeInTheDocument();
    });
    expect(screen.getAllByText('Selamawit Receiving').length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText('Total Incoming Referrals')).toBeInTheDocument();
    expect(screen.getByText('5')).toBeInTheDocument();
    expect(screen.getByText('REF-INC-402')).toBeInTheDocument();
    expect(screen.getByText('Incoming Referral Status Overview')).toBeInTheDocument();
    // Single-hospital liaison should not see an unnecessary hospital selector
    expect(screen.queryByLabelText(/Active Hospital Scope/i)).not.toBeInTheDocument();
  });

  it('shows API error alert and retries dashboard loading on failure', async () => {
    authenticateAs(RECEIVING_USER);
    const recSpy = vi
      .spyOn(liaisonApi, 'fetchReceivingDashboard')
      .mockRejectedValueOnce({
        isAxiosError: true,
        response: {
          status: 403,
          data: { detail: 'Access denied: no active receiving hospital assignment.' },
        },
      })
      .mockResolvedValueOnce(RECEIVING_FH_PAYLOAD);

    const user = userEvent.setup();
    renderRoute('/receiving');

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /no active receiving hospital assignment/i
      );
    });

    await user.click(screen.getByRole('button', { name: /Retry/i }));

    await waitFor(() => {
      expect(screen.getByText('Receiving Hospital Dashboard')).toBeInTheDocument();
    });
    expect(recSpy).toHaveBeenCalledTimes(2);
  });

  it('allows any liaison access to both Referring and Receiving dashboards while keeping Super Admin separated', async () => {
    // 1. Legacy REFERRING_LIAISON account can open /receiving cleanly
    vi.spyOn(liaisonApi, 'fetchReceivingDashboard').mockResolvedValue(RECEIVING_FH_PAYLOAD);
    authenticateAs(REFERRING_USER);
    const refToRec = renderRoute('/receiving');
    await waitFor(() => {
      expect(screen.getByText('Receiving Hospital Dashboard')).toBeInTheDocument();
    });
    expect(screen.getAllByRole('link', { name: /Referring Dashboard/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('link', { name: /Incoming Referrals/i }).length).toBeGreaterThanOrEqual(1);
    refToRec.unmount();
    vi.restoreAllMocks();

    // 2. Legacy RECEIVING_LIAISON account can open /referring cleanly
    vi.spyOn(liaisonApi, 'fetchReferringDashboard').mockResolvedValue(REFERRING_TASH_PAYLOAD);
    authenticateAs(RECEIVING_USER);
    const recToRef = renderRoute('/referring');
    await waitFor(() => {
      expect(screen.getByText('Referring Hospital Dashboard')).toBeInTheDocument();
    });
    expect(screen.getAllByRole('link', { name: /Create Referral Manually/i }).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByRole('link', { name: /Outgoing Referrals/i }).length).toBeGreaterThanOrEqual(1);
    recToRef.unmount();
    vi.restoreAllMocks();

    // 3. Super Admin blocked from liaison dashboards while /admin remains functional
    authenticateAs(SUPER_ADMIN_USER);
    const adminToRef = renderRoute('/referring');
    await waitFor(() => {
      expect(screen.getByText('Access Restricted')).toBeInTheDocument();
    });
    adminToRef.unmount();

    const adminToRec = renderRoute('/receiving');
    await waitFor(() => {
      expect(screen.getByText('Access Restricted')).toBeInTheDocument();
    });
    adminToRec.unmount();

    vi.spyOn(adminApi, 'fetchAdminOverview').mockResolvedValue({
      stats: {
        total_hospitals: 5,
        active_hospitals: 5,
        demo_seed_hospitals: 5,
        total_users: 1,
        active_users: 1,
        super_admins: 1,
        referring_liaisons: 0,
        receiving_liaisons: 0,
        active_liaison_assignments: 0,
        total_audit_events: 0,
      },
      hospitals: [],
      recent_audit_logs: [],
    });

    renderRoute('/admin');
    await waitFor(() => {
      expect(screen.getByText('Hospital Network Overview')).toBeInTheDocument();
    });
  });
});
