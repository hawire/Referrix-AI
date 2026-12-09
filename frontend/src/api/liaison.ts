import { apiClient } from './client';
import type {
  ReceivingDashboardResponse,
  ReferringDashboardResponse,
} from '../types/liaison';

export interface LiaisonDashboardQueryParams {
  hospital_id?: string;
  recent_limit?: number;
}

function buildDashboardQuery(
  params?: LiaisonDashboardQueryParams
): Record<string, string | number> | undefined {
  if (!params) {
    return undefined;
  }
  const query: Record<string, string | number> = {};
  if (params.hospital_id) {
    query.hospital_id = params.hospital_id;
  }
  if (typeof params.recent_limit === 'number') {
    query.recent_limit = params.recent_limit;
  }
  return Object.keys(query).length > 0 ? query : undefined;
}

export async function fetchReferringDashboard(
  params?: LiaisonDashboardQueryParams
): Promise<ReferringDashboardResponse> {
  const response = await apiClient.get<ReferringDashboardResponse>(
    '/api/v1/liaison/dashboard/referring',
    { params: buildDashboardQuery(params) }
  );
  return response.data;
}

export async function fetchReceivingDashboard(
  params?: LiaisonDashboardQueryParams
): Promise<ReceivingDashboardResponse> {
  const response = await apiClient.get<ReceivingDashboardResponse>(
    '/api/v1/liaison/dashboard/receiving',
    { params: buildDashboardQuery(params) }
  );
  return response.data;
}
