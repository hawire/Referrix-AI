import { apiClient } from './client';
import type {
  AdminOverviewResponse,
  AuditLogEntry,
  LiaisonAssignment,
  UserProfile,
} from '../types/auth';
import type {
  AdminUsersListParams,
  AssignmentListParams,
  CreateLiaisonAssignmentPayload,
  CreateLiaisonUserPayload,
  DepartmentCreatePayload,
  DepartmentListParams,
  DepartmentUpdatePayload,
  HospitalCreatePayload,
  HospitalDepartmentDetail,
  HospitalDetail,
  HospitalListParams,
  HospitalUpdatePayload,
  SpecialtyCreatePayload,
  SpecialtyDetail,
  SpecialtyListParams,
  SpecialtyUpdatePayload,
  UpdateLiaisonAssignmentPayload,
  UpdateLiaisonUserPayload,
} from '../types/admin';

function cleanQueryParams(
  params?: Record<string, string | boolean | undefined | null>
): Record<string, string | boolean> | undefined {
  if (!params) {
    return undefined;
  }
  const cleaned: Record<string, string | boolean> = {};
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null) {
      continue;
    }
    if (typeof value === 'string') {
      const trimmed = value.trim();
      if (!trimmed) {
        continue;
      }
      cleaned[key] = trimmed;
    } else {
      cleaned[key] = value;
    }
  }
  return Object.keys(cleaned).length > 0 ? cleaned : undefined;
}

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

// Hospitals

export async function fetchAdminHospitals(params?: HospitalListParams): Promise<HospitalDetail[]> {
  const response = await apiClient.get<HospitalDetail[]>('/api/v1/admin/hospitals', {
    params: cleanQueryParams(params as Record<string, string | boolean | undefined>),
  });
  return response.data;
}

export async function createAdminHospital(payload: HospitalCreatePayload): Promise<HospitalDetail> {
  const response = await apiClient.post<HospitalDetail>('/api/v1/admin/hospitals', payload);
  return response.data;
}

export async function fetchAdminHospitalDetail(hospitalId: string): Promise<HospitalDetail> {
  const response = await apiClient.get<HospitalDetail>(`/api/v1/admin/hospitals/${hospitalId}`);
  return response.data;
}

export async function updateAdminHospital(
  hospitalId: string,
  payload: HospitalUpdatePayload
): Promise<HospitalDetail> {
  const response = await apiClient.patch<HospitalDetail>(
    `/api/v1/admin/hospitals/${hospitalId}`,
    payload
  );
  return response.data;
}

export async function updateAdminHospitalStatus(
  hospitalId: string,
  isActive: boolean
): Promise<HospitalDetail> {
  const response = await apiClient.patch<HospitalDetail>(
    `/api/v1/admin/hospitals/${hospitalId}/status`,
    { is_active: isActive }
  );
  return response.data;
}

// Specialties

export async function fetchAdminSpecialties(
  params?: SpecialtyListParams
): Promise<SpecialtyDetail[]> {
  const response = await apiClient.get<SpecialtyDetail[]>('/api/v1/admin/specialties', {
    params: cleanQueryParams(params as Record<string, string | boolean | undefined>),
  });
  return response.data;
}

export async function createAdminSpecialty(
  payload: SpecialtyCreatePayload
): Promise<SpecialtyDetail> {
  const response = await apiClient.post<SpecialtyDetail>('/api/v1/admin/specialties', payload);
  return response.data;
}

export async function fetchAdminSpecialtyDetail(specialtyId: string): Promise<SpecialtyDetail> {
  const response = await apiClient.get<SpecialtyDetail>(
    `/api/v1/admin/specialties/${specialtyId}`
  );
  return response.data;
}

export async function updateAdminSpecialty(
  specialtyId: string,
  payload: SpecialtyUpdatePayload
): Promise<SpecialtyDetail> {
  const response = await apiClient.patch<SpecialtyDetail>(
    `/api/v1/admin/specialties/${specialtyId}`,
    payload
  );
  return response.data;
}

export async function updateAdminSpecialtyStatus(
  specialtyId: string,
  isActive: boolean
): Promise<SpecialtyDetail> {
  const response = await apiClient.patch<SpecialtyDetail>(
    `/api/v1/admin/specialties/${specialtyId}/status`,
    { is_active: isActive }
  );
  return response.data;
}

// Hospital Departments

export async function fetchHospitalDepartments(
  hospitalId: string,
  params?: DepartmentListParams
): Promise<HospitalDepartmentDetail[]> {
  const response = await apiClient.get<HospitalDepartmentDetail[]>(
    `/api/v1/admin/hospitals/${hospitalId}/departments`,
    {
      params: cleanQueryParams(params as Record<string, string | boolean | undefined>),
    }
  );
  return response.data;
}

export async function createHospitalDepartment(
  hospitalId: string,
  payload: DepartmentCreatePayload
): Promise<HospitalDepartmentDetail> {
  const response = await apiClient.post<HospitalDepartmentDetail>(
    `/api/v1/admin/hospitals/${hospitalId}/departments`,
    payload
  );
  return response.data;
}

export async function fetchHospitalDepartmentDetail(
  hospitalId: string,
  departmentId: string
): Promise<HospitalDepartmentDetail> {
  const response = await apiClient.get<HospitalDepartmentDetail>(
    `/api/v1/admin/hospitals/${hospitalId}/departments/${departmentId}`
  );
  return response.data;
}

export async function updateHospitalDepartment(
  hospitalId: string,
  departmentId: string,
  payload: DepartmentUpdatePayload
): Promise<HospitalDepartmentDetail> {
  const response = await apiClient.patch<HospitalDepartmentDetail>(
    `/api/v1/admin/hospitals/${hospitalId}/departments/${departmentId}`,
    payload
  );
  return response.data;
}

export async function updateHospitalDepartmentStatus(
  hospitalId: string,
  departmentId: string,
  isActive: boolean
): Promise<HospitalDepartmentDetail> {
  const response = await apiClient.patch<HospitalDepartmentDetail>(
    `/api/v1/admin/hospitals/${hospitalId}/departments/${departmentId}/status`,
    { is_active: isActive }
  );
  return response.data;
}

// Liaisons & Hospital Assignments

export async function fetchAdminUsers(params?: AdminUsersListParams): Promise<UserProfile[]> {
  const response = await apiClient.get<UserProfile[]>('/api/v1/admin/users', {
    params: cleanQueryParams(params as Record<string, string | boolean | undefined>),
  });
  return response.data;
}

export async function createAdminLiaisonUser(
  payload: CreateLiaisonUserPayload
): Promise<UserProfile> {
  const response = await apiClient.post<UserProfile>('/api/v1/admin/users', payload);
  return response.data;
}

export async function fetchAdminUserDetail(userId: string): Promise<UserProfile> {
  const response = await apiClient.get<UserProfile>(`/api/v1/admin/users/${userId}`);
  return response.data;
}

export async function updateAdminLiaisonUser(
  userId: string,
  payload: UpdateLiaisonUserPayload
): Promise<UserProfile> {
  const response = await apiClient.patch<UserProfile>(`/api/v1/admin/users/${userId}`, payload);
  return response.data;
}

export async function assignUserPrimaryHospital(
  userId: string,
  hospitalId: string | null
): Promise<UserProfile> {
  const response = await apiClient.patch<UserProfile>(`/api/v1/admin/users/${userId}/hospital`, {
    hospital_id: hospitalId,
  });
  return response.data;
}

export async function updateAdminUserStatus(
  userId: string,
  isActive: boolean
): Promise<UserProfile> {
  const response = await apiClient.patch<UserProfile>(`/api/v1/admin/users/${userId}/status`, {
    is_active: isActive,
  });
  return response.data;
}

export async function fetchUserAssignments(
  userId: string,
  params?: AssignmentListParams
): Promise<LiaisonAssignment[]> {
  const response = await apiClient.get<LiaisonAssignment[]>(
    `/api/v1/admin/users/${userId}/assignments`,
    {
      params: cleanQueryParams(params as Record<string, string | boolean | undefined>),
    }
  );
  return response.data;
}

export async function createLiaisonAssignment(
  userId: string,
  payload: CreateLiaisonAssignmentPayload
): Promise<LiaisonAssignment> {
  const response = await apiClient.post<LiaisonAssignment>(
    `/api/v1/admin/users/${userId}/assignments`,
    payload
  );
  return response.data;
}

export async function updateLiaisonAssignment(
  assignmentId: string,
  payload: UpdateLiaisonAssignmentPayload
): Promise<LiaisonAssignment> {
  const response = await apiClient.patch<LiaisonAssignment>(
    `/api/v1/admin/assignments/${assignmentId}`,
    payload
  );
  return response.data;
}

export async function updateAssignmentStatus(
  assignmentId: string,
  isActive: boolean
): Promise<LiaisonAssignment> {
  const response = await apiClient.patch<LiaisonAssignment>(
    `/api/v1/admin/assignments/${assignmentId}/status`,
    { is_active: isActive }
  );
  return response.data;
}
