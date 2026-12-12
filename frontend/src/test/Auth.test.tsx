import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as adminApi from '../api/admin';
import * as authApi from '../api/auth';
import type { UserProfile } from '../types/auth';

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

const REFERRING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000002',
  email: 'ref@gondar-hospital.org',
  full_name: 'Gondar Liaison',
  role: 'REFERRING_LIAISON',
  phone: null,
  primary_hospital_id: '11111111-1111-1111-1111-111111111111',
  primary_hospital: {
    id: '11111111-1111-1111-1111-111111111111',
    code: 'UOG-CSH',
    name: 'University of Gondar Comprehensive Specialized Hospital',
    city: 'Gondar',
    region: 'Amhara',
    facility_level: 'Comprehensive Specialized Hospital',
    is_active: true,
    is_demo_seed: true,
    data_origin: 'DEMO_SEED',
  },
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [],
};

const RECEIVING_USER: UserProfile = {
  id: '00000000-0000-0000-0000-000000000003',
  email: 'recv@bahrdar-hospital.org',
  full_name: 'Bahir Dar Receiving Liaison',
  role: 'RECEIVING_LIAISON',
  phone: null,
  primary_hospital_id: '22222222-2222-2222-2222-222222222222',
  primary_hospital: {
    id: '22222222-2222-2222-2222-222222222222',
    code: 'FH-CSH',
    name: 'Felege Hiwot Comprehensive Specialized Hospital',
    city: 'Bahir Dar',
    region: 'Amhara',
    facility_level: 'Comprehensive Specialized Hospital',
    is_active: true,
    is_demo_seed: true,
    data_origin: 'DEMO_SEED',
  },
  is_active: true,
  last_login_at: '2026-11-12T01:00:00Z',
  created_at: '2026-11-12T00:00:00Z',
  liaison_assignments: [],
};

function renderWithRoute(initialRoute: string) {
  return render(
    <MemoryRouter initialEntries={[initialRoute]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('Phase 3 Authentication & Super Admin Shell', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('redirects unauthenticated protected routes to the login page', async () => {
    renderWithRoute('/admin');

    await waitFor(() => {
      expect(screen.getByText('Referrix AI Portal')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: /Sign In/i })).toBeInTheDocument();
  });

  it('validates login form inputs before submitting', async () => {
    const loginSpy = vi.spyOn(authApi, 'loginRequest');
    const user = userEvent.setup();

    renderWithRoute('/login');

    await user.type(screen.getByLabelText(/Email Address/i), 'invalid-email');
    await user.click(screen.getByRole('button', { name: /Sign In/i }));

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Please enter a valid institutional email address.'
    );
    expect(loginSpy).not.toHaveBeenCalled();
  });

  it('signs in as Super Admin, displays network overview, and logs out cleanly', async () => {
    const validToken = createFakeJwt(1800);
    vi.spyOn(authApi, 'loginRequest').mockResolvedValue({
      access_token: validToken,
      token_type: 'bearer',
      expires_in: 1800,
      expires_at: '2026-11-12T02:00:00Z',
      user: SUPER_ADMIN_USER,
    });
    vi.spyOn(authApi, 'logoutRequest').mockResolvedValue(undefined);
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
        total_audit_events: 1,
      },
      hospitals: [
        {
          id: '11111111-1111-1111-1111-111111111111',
          code: 'UOG-CSH',
          name: 'University of Gondar Comprehensive Specialized Hospital',
          city: 'Gondar',
          region: 'Amhara',
          facility_level: 'Comprehensive Specialized Hospital',
          is_active: true,
          is_demo_seed: true,
          data_origin: 'DEMO_SEED',
        },
      ],
      recent_audit_logs: [],
    });

    const user = userEvent.setup();
    renderWithRoute('/login');

    await user.type(screen.getByLabelText(/Email Address/i), 'admin@referrix-health.org');
    await user.type(screen.getByLabelText(/^Password$/i), 'SuperSecretPass!2026');
    await user.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByText('Hospital Network Overview')).toBeInTheDocument();
    });

    expect(screen.getAllByText('Network Super Admin').length).toBeGreaterThanOrEqual(2);
    expect(
      screen.getByText('University of Gondar Comprehensive Specialized Hospital')
    ).toBeInTheDocument();
    expect(screen.getByText('No system activity recorded yet.')).toBeInTheDocument();
    expect(window.localStorage.getItem('referrix_access_token')).toBe(validToken);

    await user.click(screen.getByRole('button', { name: /Sign Out/i }));

    await waitFor(() => {
      expect(screen.getByText('Referrix AI Portal')).toBeInTheDocument();
    });
    expect(window.localStorage.getItem('referrix_access_token')).toBeNull();
  });

  it('blocks non-Super Admin roles from Super Admin routes', async () => {
    window.localStorage.setItem('referrix_access_token', createFakeJwt(1800));
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(REFERRING_USER);

    renderWithRoute('/admin');

    await waitFor(() => {
      expect(screen.getByText('Access Restricted')).toBeInTheDocument();
    });
    expect(screen.getByRole('link', { name: /Return to Your Workspace/i })).toHaveAttribute(
      'href',
      '/referring'
    );
  });

  it('handles expired stored JWT tokens and prompts re-authentication', async () => {
    window.localStorage.setItem('referrix_access_token', createFakeJwt(-60));

    renderWithRoute('/admin');

    await waitFor(() => {
      expect(screen.getByText(/Your session has expired\. Please sign in again\./i)).toBeInTheDocument();
    });
    expect(window.localStorage.getItem('referrix_access_token')).toBeNull();
  });

  it('clears stored token and prompts login when backend returns 401 on a protected call', async () => {
    const validToken = createFakeJwt(1800);
    window.localStorage.setItem('referrix_access_token', validToken);
    vi.spyOn(authApi, 'fetchCurrentUser').mockResolvedValue(SUPER_ADMIN_USER);

    const { apiClient } = await import('../api/client');
    vi.spyOn(apiClient, 'get').mockRejectedValueOnce({
      isAxiosError: true,
      config: { url: '/api/v1/admin/overview', headers: { Authorization: `Bearer ${validToken}` } },
      response: { status: 401 },
    });

    // Trigger response error interceptor directly as Axios does on HTTP 401
    const handlers = (
      apiClient.interceptors.response as unknown as {
        handlers: Array<{ rejected?: (err: unknown) => Promise<never> }>;
      }
    ).handlers;

    renderWithRoute('/admin');

    await waitFor(() => {
      expect(screen.getByText('Hospital Network Overview')).toBeInTheDocument();
    });

    await expect(
      handlers[0].rejected?.({
        config: {
          url: '/api/v1/admin/overview',
          headers: { Authorization: `Bearer ${validToken}` },
        },
        response: { status: 401 },
      })
    ).rejects.toBeDefined();

    await waitFor(() => {
      expect(
        screen.getByText(/Your session has expired\. Please sign in again\./i)
      ).toBeInTheDocument();
    });
    expect(window.localStorage.getItem('referrix_access_token')).toBeNull();
  });

  it('redirects referring and receiving liaisons to their role dashboards upon sign-in', async () => {
    const validToken = createFakeJwt(1800);
    vi.spyOn(authApi, 'loginRequest')
      .mockResolvedValueOnce({
        access_token: validToken,
        token_type: 'bearer',
        expires_in: 1800,
        expires_at: '2026-11-12T02:00:00Z',
        user: REFERRING_USER,
      })
      .mockResolvedValueOnce({
        access_token: validToken,
        token_type: 'bearer',
        expires_in: 1800,
        expires_at: '2026-11-12T02:00:00Z',
        user: RECEIVING_USER,
      });

    const user = userEvent.setup();
    const firstRender = renderWithRoute('/login');

    await user.type(screen.getByLabelText(/Email Address/i), 'gondar@referrix.org');
    await user.type(screen.getByLabelText(/^Password$/i), 'ValidPass!2026');
    await user.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByRole('link', { name: /Referring Dashboard/i })).toBeInTheDocument();
    });
    firstRender.unmount();
    window.localStorage.clear();

    renderWithRoute('/login');
    await user.type(screen.getByLabelText(/Email Address/i), 'bahrdar@referrix.org');
    await user.type(screen.getByLabelText(/^Password$/i), 'ValidPass!2026');
    await user.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByRole('link', { name: /Receiving Dashboard/i })).toBeInTheDocument();
    });
  });

  it('distinguishes backend connectivity errors from invalid credential responses on login', async () => {
    const networkErr = Object.assign(new Error('Network Error'), { isAxiosError: true });
    const badCredsErr = Object.assign(new Error('Request failed with status code 401'), {
      isAxiosError: true,
      response: { status: 401, data: { detail: 'Invalid email or password.' } },
    });

    vi.spyOn(authApi, 'loginRequest')
      .mockRejectedValueOnce(networkErr)
      .mockRejectedValueOnce(badCredsErr);

    const user = userEvent.setup();
    renderWithRoute('/login');

    await user.type(screen.getByLabelText(/Email Address/i), 'admin@referrix.org');
    await user.type(screen.getByLabelText(/^Password$/i), 'SomePass!2026');
    await user.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(
        /Unable to reach the Referrix AI authentication server/i
      );
    });

    await user.click(screen.getByRole('button', { name: /Sign In/i }));
    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid email or password.');
    });
  });
});
