import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from '../App';
import * as healthApi from '../api/health';

describe('Phase 1 Frontend Shell', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('displays live backend health status when the health endpoint responds', async () => {
    vi.spyOn(healthApi, 'fetchSystemHealth').mockResolvedValue({
      status: 'ok',
      service: 'Referrix AI',
      version: '0.1.0',
      environment: 'development',
      phase: 'Phase 1 - Project Architecture and Initialization',
      database: 'pending_phase_2',
      timestamp: '2026-11-12T00:00:00Z',
    });

    render(
      <MemoryRouter>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(screen.getByText('Referrix AI')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText(/Backend Online:/i)).toBeInTheDocument();
    });

    expect(screen.getByText('pending_phase_2')).toBeInTheDocument();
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
        phase: 'Phase 1 - Project Architecture and Initialization',
        database: 'pending_phase_2',
        timestamp: '2026-11-12T00:00:00Z',
      });

    const user = userEvent.setup();

    render(
      <MemoryRouter>
        <AppRoutes />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Backend Service Unavailable');
    });

    await user.click(screen.getByRole('button', { name: /Retry Connection/i }));

    await waitFor(() => {
      expect(screen.getByText(/Backend Online:/i)).toBeInTheDocument();
    });
    expect(spy).toHaveBeenCalledTimes(2);
  });
});
