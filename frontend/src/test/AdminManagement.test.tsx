import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as adminApi from '../api/admin';
import * as authApi from '../api/auth';
import type {
  HospitalDepartmentDetail,
  HospitalDetail,
  SpecialtyDetail,
} from '../types/admin';
import type { LiaisonAssignment, UserProfile } from '../types/auth';

function createFakeJwt(expOffsetSeconds: number): string {
  const header = window.btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' }));
  const payload = window.btoa(
    JSON.stringify({
      sub: '00000000-0000-0000-0000-000000000001',
      exp: Math.floor(Date.now() / 1000) + expOffsetSeconds,
    })
  );
  return `${header}.${payload}.signature`;
}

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

const HOSP_TASH: HospitalDetail = {
  id: '11111111-1111-1111-1111-111111111111',
  code: 'TASH',
  name: 'Tikur Anbessa Specialized Hospital',
  city: 'Addis Ababa',
  region: 'Addis Ababa',
  country: 'Ethiopia',
  address: 'Lideta Sub-City',
  facility_level: 'Specialized Hospital',
  contact_phone: '+251115511211',
  contact_email: 'info@tash-health.org',
  notes: 'Seeded hospital',
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  department_count: 1,
  active_liaison_count: 1,
};

const HOSP_UOG: HospitalDetail = {
  id: '22222222-2222-2222-2222-222222222222',
  code: 'UOG-CSH',
  name: 'University of Gondar Comprehensive Specialized Hospital',
  city: 'Gondar',
  region: 'Amhara',
  country: 'Ethiopia',
  address: null,
  facility_level: 'Comprehensive Specialized Hospital',
  contact_phone: null,
  contact_email: null,
  notes: null,
  is_active: true,
  is_demo_seed: true,
  data_origin: 'DEMO_SEED',
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  department_count: 1,
  active_liaison_count: 1,
};

const HOSP_INACTIVE: HospitalDetail = {
  ...HOSP_UOG,
  id: '33333333-3333-3333-3333-333333333333',
  code: 'DB-CSH',
  name: 'Debre Berhan Comprehensive Specialized Hospital',
  city: 'Debre Berhan',
  is_active: false,
  department_count: 0,
  active_liaison_count: 0,
};

const SPEC_CARD: SpecialtyDetail = {
  id: 'aaaa1111-1111-1111-1111-111111111111',
  code: 'CARD',
  name: 'Cardiology',
  category: 'Medical',
  description: 'Acute cardiac care.',
  is_active: true,
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  department_count: 1,
};

const SPEC_INACTIVE: SpecialtyDetail = {
  id: 'aaaa2222-2222-2222-2222-222222222222',
  code: 'LEGACY',
  name: 'Retired Specialty',
  category: 'Other',
  description: null,
  is_active: false,
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  department_count: 0,
};

const DEPT_TASH_CARD: HospitalDepartmentDetail = {
  id: 'dddd1111-1111-1111-1111-111111111111',
  hospital_id: HOSP_TASH.id,
  specialty_id: SPEC_CARD.id,
  specialty: SPEC_CARD,
  name: 'Cardiac ICU',
  code: 'CCU',
  description: 'Adult coronary care unit',
  is_active: true,
  is_demo_data: false,
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  active_liaison_count: 1,
  resource_count: 0,
};

const DEPT_TASH_INACTIVE: HospitalDepartmentDetail = {
  id: 'dddd2222-2222-2222-2222-222222222222',
  hospital_id: HOSP_TASH.id,
  specialty_id: null,
  specialty: null,
  name: 'Old Annex',
  code: 'OLD',
  description: null,
  is_active: false,
  is_demo_data: false,
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  active_liaison_count: 0,
  resource_count: 0,
};

const DEPT_UOG_SURG: HospitalDepartmentDetail = {
  id: 'dddd3333-3333-3333-3333-333333333333',
  hospital_id: HOSP_UOG.id,
  specialty_id: null,
  specialty: null,
  name: 'General Surgery',
  code: 'SURG',
  description: null,
  is_active: true,
  is_demo_data: false,
  created_at: '2026-11-12T00:00:00Z',
  updated_at: '2026-11-12T00:00:00Z',
  active_liaison_count: 1,
  resource_count: 0,
};

const LIAISON_USER: UserProfile = {
  id: '99991111-1111-1111-1111-111111111111',
  email: 'abebe.tadesse@tash-health.org',
  full_name: 'Dr. Abebe Tadesse',
  role: 'REFERRING_LIAISON',
  phone: '+251911000111',
  primary_hospital_id: HOSP_TASH.id,
  primary_hospital: HOSP_TASH,
  is_active: true,
  last_login_at: null,
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [
    {
      id: 'bbbb1111-1111-1111-1111-111111111111',
      user_id: '99991111-1111-1111-1111-111111111111',
      hospital_id: HOSP_TASH.id,
      department_id: DEPT_TASH_CARD.id,
      liaison_role: 'REFERRING',
      is_primary: true,
      is_active: true,
      assigned_at: '2026-11-12T00:00:00Z',
      hospital: HOSP_TASH,
      department: DEPT_TASH_CARD,
    },
    {
      id: 'bbbb2222-2222-2222-2222-222222222222',
      user_id: '99991111-1111-1111-1111-111111111111',
      hospital_id: HOSP_UOG.id,
      department_id: DEPT_UOG_SURG.id,
      liaison_role: 'REFERRING',
      is_primary: false,
      is_active: true,
      assigned_at: '2026-11-12T01:00:00Z',
      hospital: HOSP_UOG,
      department: DEPT_UOG_SURG,
    },
  ],
};

const HISTORICAL_ASSIGNMENT: LiaisonAssignment = {
  id: 'bbbb3333-3333-3333-3333-333333333333',
  user_id: LIAISON_USER.id,
  hospital_id: HOSP_INACTIVE.id,
  department_id: null,
  liaison_role: 'RECEIVING',
  is_primary: false,
  is_active: false,
  assigned_at: '2026-11-10T00:00:00Z',
  hospital: HOSP_INACTIVE,
  department: null,
};

function authenticateAsSuperAdmin() {
  window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
  vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(SUPER_ADMIN_USER);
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

describe('Phase 4 Step 4: Super Admin Hospital, Department, Specialty & Liaison UI', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('lists, filters, registers, edits, and confirms deactivation on Hospital Management', async () => {
    authenticateAsSuperAdmin();
    const listSpy = vi
      .spyOn(adminApi, 'fetchAdminHospitals')
      .mockResolvedValueOnce([HOSP_TASH, HOSP_UOG])
      .mockResolvedValueOnce([HOSP_UOG])
      .mockResolvedValueOnce([HOSP_TASH, HOSP_UOG])
      .mockResolvedValue([{ ...HOSP_TASH, is_active: false }, HOSP_UOG]);

    const createSpy = vi.spyOn(adminApi, 'createAdminHospital').mockResolvedValue({
      ...HOSP_UOG,
      id: '44444444-4444-4444-4444-444444444444',
      code: 'SPHMMC',
      name: "St. Paul's Hospital",
      city: 'Addis Ababa',
      is_demo_seed: false,
      data_origin: 'ADMIN_REGISTERED',
    });

    const statusSpy = vi
      .spyOn(adminApi, 'updateAdminHospitalStatus')
      .mockResolvedValue({ ...HOSP_TASH, is_active: false });

    const user = userEvent.setup();
    renderRoute('/admin/hospitals');

    await waitFor(() => {
      expect(screen.getByText('Tikur Anbessa Specialized Hospital')).toBeInTheDocument();
    });
    expect(screen.getByText('University of Gondar Comprehensive Specialized Hospital')).toBeInTheDocument();

    // Filter by search query
    await user.type(screen.getByLabelText(/Search Name or Code/i), 'Gondar');
    await waitFor(() => {
      expect(listSpy).toHaveBeenCalledWith(expect.objectContaining({ q: 'Gondar' }));
    });

    // Register a new hospital
    await user.click(screen.getByRole('button', { name: /Register Hospital/i }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText(/Hospital Code/i), 'sphmmc');
    await user.type(within(dialog).getByLabelText(/Hospital Name/i), "St. Paul's Hospital");
    await user.type(within(dialog).getByLabelText(/City \*/i), 'Addis Ababa');
    await user.click(within(dialog).getByRole('button', { name: /Register Hospital/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          code: 'SPHMMC',
          name: "St. Paul's Hospital",
          city: 'Addis Ababa',
        })
      );
    });
    expect(screen.getByRole('status')).toHaveTextContent(/registered successfully/i);

    // Deactivate triggers confirmation dialog first
    const deactivateButtons = screen.getAllByRole('button', { name: /Deactivate/i });
    await user.click(deactivateButtons[0]);

    const confirmDialog = screen.getByRole('dialog');
    expect(within(confirmDialog).getByText(/Deactivate "Tikur Anbessa Specialized Hospital"\?/i)).toBeInTheDocument();
    expect(statusSpy).not.toHaveBeenCalled();

    await user.click(within(confirmDialog).getByRole('button', { name: /Deactivate Hospital/i }));
    await waitFor(() => {
      expect(statusSpy).toHaveBeenCalledWith(HOSP_TASH.id, false);
    });
  });

  it('manages specialties and associates only active specialties with hospital departments', async () => {
    authenticateAsSuperAdmin();
    vi.spyOn(adminApi, 'fetchAdminSpecialties').mockResolvedValue([SPEC_CARD, SPEC_INACTIVE]);
    const createSpecSpy = vi.spyOn(adminApi, 'createAdminSpecialty').mockResolvedValue({
      ...SPEC_CARD,
      id: 'aaaa3333-3333-3333-3333-333333333333',
      code: 'NEURO',
      name: 'Neurosurgery',
      category: 'Surgical',
      department_count: 0,
    });

    vi.spyOn(adminApi, 'fetchAdminHospitalDetail').mockResolvedValue(HOSP_TASH);
    vi.spyOn(adminApi, 'fetchHospitalDepartments').mockResolvedValue([DEPT_TASH_CARD]);
    const createDeptSpy = vi
      .spyOn(adminApi, 'createHospitalDepartment')
      .mockResolvedValue({
        ...DEPT_TASH_CARD,
        id: 'dddd4444-4444-4444-4444-444444444444',
        name: 'Interventional Cardiology',
        code: 'ICARD',
      });

    const user = userEvent.setup();

    // 1. Test Specialty Catalog tab / route
    const firstRender = renderRoute('/admin/specialties');
    await waitFor(() => {
      expect(screen.getByText('Canonical Specialty Catalog')).toBeInTheDocument();
      expect(screen.getByText('Cardiology')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Add Specialty/i }));
    const specDialog = screen.getByRole('dialog');
    await user.type(within(specDialog).getByLabelText(/Specialty Code/i), 'neuro');
    await user.type(within(specDialog).getByLabelText(/Specialty Name/i), 'Neurosurgery');
    await user.type(within(specDialog).getByLabelText(/Category/i), 'Surgical');
    await user.click(within(specDialog).getByRole('button', { name: /Create Specialty/i }));

    await waitFor(() => {
      expect(createSpecSpy).toHaveBeenCalledWith(
        expect.objectContaining({ code: 'NEURO', name: 'Neurosurgery', category: 'Surgical' })
      );
    });
    firstRender.unmount();

    // 2. Test Department management inside Hospital Detail view
    renderRoute(`/admin/hospitals/${HOSP_TASH.id}`);
    await waitFor(() => {
      expect(screen.getByText('Cardiac ICU')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Add Department/i }));
    const deptDialog = screen.getByRole('dialog');

    // Inactive specialty must NOT appear as selectable option for new department
    const specialtySelect = within(deptDialog).getByLabelText(/Canonical Specialty/i);
    expect(within(specialtySelect).queryByText(/Retired Specialty/i)).not.toBeInTheDocument();

    await user.type(within(deptDialog).getByLabelText(/Department Name/i), 'Interventional Cardiology');
    await user.type(within(deptDialog).getByLabelText(/Department Code/i), 'icard');
    await user.selectOptions(specialtySelect, SPEC_CARD.id);
    await user.click(within(deptDialog).getByRole('button', { name: /Create Department/i }));

    await waitFor(() => {
      expect(createDeptSpy).toHaveBeenCalledWith(
        HOSP_TASH.id,
        expect.objectContaining({
          name: 'Interventional Cardiology',
          code: 'ICARD',
          specialty_id: SPEC_CARD.id,
        })
      );
    });
  });

  it('manages liaisons, filters secondary hospital assignments, and manages assignment history', async () => {
    authenticateAsSuperAdmin();
    vi.spyOn(adminApi, 'fetchAdminHospitals').mockResolvedValue([
      HOSP_TASH,
      HOSP_UOG,
      HOSP_INACTIVE,
    ]);
    const listUsersSpy = vi
      .spyOn(adminApi, 'fetchAdminUsers')
      .mockResolvedValue([LIAISON_USER]);

    vi.spyOn(adminApi, 'fetchHospitalDepartments').mockImplementation(async (hospitalId) => {
      if (hospitalId === HOSP_TASH.id) {
        return [DEPT_TASH_CARD, DEPT_TASH_INACTIVE];
      }
      return [DEPT_UOG_SURG];
    });

    const user = userEvent.setup();

    // 1. Liaison directory & secondary hospital filter
    const listRender = renderRoute('/admin/liaisons');
    await waitFor(() => {
      expect(screen.getByText('Dr. Abebe Tadesse')).toBeInTheDocument();
    });
    expect(screen.queryByText(/hashed_password/i)).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText(/Assigned Hospital/i), HOSP_UOG.id);
    await waitFor(() => {
      expect(listUsersSpy).toHaveBeenCalledWith(
        expect.objectContaining({ hospital_id: HOSP_UOG.id, liaisons_only: true })
      );
    });

    // Open Create Liaison modal and ensure inactive hospital/departments cannot be chosen
    await user.click(screen.getByRole('button', { name: /Create Liaison Account/i }));
    const createDialog = screen.getByRole('dialog');
    const hospSelect = within(createDialog).getByLabelText(/Primary Hospital/i);
    expect(within(hospSelect).queryByText(/Debre Berhan/i)).not.toBeInTheDocument();

    await user.selectOptions(hospSelect, HOSP_TASH.id);
    await waitFor(() => {
      expect(
        within(within(createDialog).getByLabelText(/Primary Department/i)).getByText(/Cardiac ICU/i)
      ).toBeInTheDocument();
    });
    expect(
      within(within(createDialog).getByLabelText(/Primary Department/i)).queryByText(/Old Annex/i)
    ).not.toBeInTheDocument();
    listRender.unmount();

    // 2. Liaison detail & assignment history page
    vi.spyOn(adminApi, 'fetchAdminUserDetail').mockResolvedValue(LIAISON_USER);
    vi.spyOn(adminApi, 'fetchUserAssignments').mockResolvedValue([
      ...LIAISON_USER.liaison_assignments,
      HISTORICAL_ASSIGNMENT,
    ]);
    const updateAssignSpy = vi
      .spyOn(adminApi, 'updateLiaisonAssignment')
      .mockResolvedValue({ ...LIAISON_USER.liaison_assignments[1], is_primary: true });
    const statusAssignSpy = vi
      .spyOn(adminApi, 'updateAssignmentStatus')
      .mockResolvedValue({ ...LIAISON_USER.liaison_assignments[0], is_active: false, is_primary: false });

    renderRoute(`/admin/liaisons/${LIAISON_USER.id}`);
    await waitFor(() => {
      expect(screen.getByText('Hospital Assignments & History')).toBeInTheDocument();
    });

    // Historical inactive assignment is visible AND its Activate button is disabled while hospital is inactive
    expect(screen.getByText('Debre Berhan Comprehensive Specialized Hospital')).toBeInTheDocument();
    const disabledActivateBtn = screen.getByRole('button', { name: /^Activate$/i });
    expect(disabledActivateBtn).toBeDisabled();

    // Promote secondary UOG assignment to primary
    await user.click(screen.getByRole('button', { name: /Set Primary/i }));
    await waitFor(() => {
      expect(updateAssignSpy).toHaveBeenCalledWith(LIAISON_USER.liaison_assignments[1].id, {
        is_primary: true,
      });
    });

    // Deactivate assignment requires confirmation
    const deactAssignButtons = screen.getAllByRole('button', { name: /^Deactivate$/i });
    await user.click(deactAssignButtons[0]);
    const confirmAssignDialog = screen.getByRole('dialog');
    await user.click(
      within(confirmAssignDialog).getByRole('button', { name: /Deactivate Assignment/i })
    );
    await waitFor(() => {
      expect(statusAssignSpy).toHaveBeenCalledWith(LIAISON_USER.liaison_assignments[0].id, false);
    });
  });

  it('surfaces backend conflict errors cleanly and updates liaison profile and role', async () => {
    authenticateAsSuperAdmin();
    vi.spyOn(adminApi, 'fetchAdminHospitals').mockResolvedValue([HOSP_TASH]);
    vi.spyOn(adminApi, 'createAdminHospital').mockRejectedValue({
      isAxiosError: true,
      response: {
        status: 409,
        data: { detail: "A hospital with code 'TASH' already exists." },
      },
    });

    const user = userEvent.setup();
    const hospView = renderRoute('/admin/hospitals');

    await waitFor(() => {
      expect(screen.getByText('Tikur Anbessa Specialized Hospital')).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Register Hospital/i }));
    const dialog = screen.getByRole('dialog');
    await user.type(within(dialog).getByLabelText(/Hospital Code/i), 'tash');
    await user.type(within(dialog).getByLabelText(/Hospital Name/i), 'Duplicate Hospital');
    await user.type(within(dialog).getByLabelText(/City \*/i), 'Addis Ababa');
    await user.click(within(dialog).getByRole('button', { name: /Register Hospital/i }));

    await waitFor(() => {
      expect(within(dialog).getByRole('alert')).toHaveTextContent(
        "A hospital with code 'TASH' already exists."
      );
    });
    hospView.unmount();

    // Update liaison profile & role on detail page
    vi.spyOn(adminApi, 'fetchAdminUserDetail').mockResolvedValue(LIAISON_USER);
    vi.spyOn(adminApi, 'fetchUserAssignments').mockResolvedValue(LIAISON_USER.liaison_assignments);
    const updateUserSpy = vi.spyOn(adminApi, 'updateAdminLiaisonUser').mockResolvedValue({
      ...LIAISON_USER,
      full_name: 'Dr. Abebe Updated',
      role: 'RECEIVING_LIAISON',
    });

    renderRoute(`/admin/liaisons/${LIAISON_USER.id}`);
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /Edit Profile & Role/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole('button', { name: /Edit Profile & Role/i }));
    const editDialog = screen.getByRole('dialog');
    const nameInput = within(editDialog).getByLabelText(/Full Name/i);
    await user.clear(nameInput);
    await user.type(nameInput, 'Dr. Abebe Updated');
    await user.selectOptions(
      within(editDialog).getByLabelText(/Liaison Role/i),
      'RECEIVING_LIAISON'
    );
    await user.click(within(editDialog).getByRole('button', { name: /Save Liaison Changes/i }));

    await waitFor(() => {
      expect(updateUserSpy).toHaveBeenCalledWith(
        LIAISON_USER.id,
        expect.objectContaining({
          full_name: 'Dr. Abebe Updated',
          role: 'RECEIVING_LIAISON',
        })
      );
    });
    expect(screen.getByRole('status')).toHaveTextContent(/Profile updated for Dr\. Abebe Updated\./i);
  });

  it('blocks non-Super Admin users from Phase 4 management routes', async () => {
    window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(LIAISON_USER);

    renderRoute('/admin/hospitals');
    await waitFor(() => {
      expect(screen.getByText('Access Restricted')).toBeInTheDocument();
    });
  });
});
