import { apiClient } from './client';
import type { HealthStatus } from '../types/health';

export async function fetchSystemHealth(): Promise<HealthStatus> {
  const response = await apiClient.get<HealthStatus>('/api/v1/health');
  return response.data;
}
