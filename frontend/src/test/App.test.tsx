import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import * as healthApi from '../api/health';

function renderHealthRoute() {
  return render(
    <MemoryRouter initialEntries={['/health']}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>
  );
}

describe('Platform Shell & Health Status', () => {
  afterEach(() => {
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it('displays live backend and connected database status when healthy', async () => {
    vi.spyOn(healthApi, 'fetchSystemHealth').mockResolvedValue({
      status: 'ok',
      service: 'Referrix AI',
      version: '0.1.0',
      environment: 'development',
      phase: 'Phase 3 - Authentication and Super Admin',
      database: 'connected',
      database_detail: null,
      timestamp: '2026-11-12T00:00:00Z',
    });

    renderHealthRoute();

    expect(screen.getByText('Referrix AI')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Backend & Database Online:/i)).toBeInTheDocument();
    });

    expect(screen.getByText('connected')).toBeInTheDocument();
  });

  it('displays degraded status honestly when database is unavailable', async () => {
    vi.spyOn(healthApi, 'fetchSystemHealth').mockResolvedValue({
      status: 'degraded',
      service: 'Referrix AI',
      version: '0.1.0',
      environment: 'development',
      phase: 'Phase 3 - Authentication and Super Admin',
      database: 'unavailable',
      database_detail: 'Database connection failed (OperationalError).',
      timestamp: '2026-11-12T00:00:00Z',
    });

    renderHealthRoute();

    await waitFor(() => {
      expect(screen.getByText(/Backend Online \(Database Degraded\):/i)).toBeInTheDocument();
    });

    expect(screen.getByText('unavailable')).toBeInTheDocument();
    expect(screen.getByText(/Database connection failed/i)).toBeInTheDocument();
  });

  it('shows an error alert and retries when backend health check fails', async () => {
    const spy = vi
      .spyOn(healthApi, 'fetchSystemHealth')
      .mockRejectedValueOnce(new Error('Network Error'))
      .mockResolvedValueOnce({
        status: 'ok',
        service: 'Referrix AI',
        version: '0.1.0',
        environment: 'development',
        phase: 'Phase 3 - Authentication and Super Admin',
        database: 'connected',
        database_detail: null,
        timestamp: '2026-11-12T00:00:00Z',
      });

    const user = userEvent.setup();

    renderHealthRoute();

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Backend Service Unavailable');
    });

    await user.click(screen.getByRole('button', { name: /Retry Connection/i }));

    await waitFor(() => {
      expect(screen.getByText(/Backend & Database Online:/i)).toBeInTheDocument();
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
