import { apiClient } from './client';
import type { AdminOverviewResponse, AuditLogEntry } from '../types/auth';

export async function fetchAdminOverview(): Promise<AdminOverviewResponse> {
  const response = await apiClient.get<AdminOverviewResponse>('/api/v1/admin/overview');
  return response.data;
}

export async function fetchAuditLogs(limit = 25): Promise<AuditLogEntry[]> {
  const response = await apiClient.get<AuditLogEntry[]>('/api/v1/admin/audit-logs', {
    params: { limit },
  });
  return response.data;
}
