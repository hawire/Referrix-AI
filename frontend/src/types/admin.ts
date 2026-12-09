import type {
  DataOrigin,
  DepartmentSummary,
  HospitalSummary,
  LiaisonRole,
  UserRole,
} from './auth';

export type { DepartmentSummary };

export interface HospitalDetail extends HospitalSummary {
  country: string;
  address: string | null;
  contact_phone: string | null;
  contact_email: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
  department_count: number;
  active_liaison_count: number;
}

export interface HospitalListParams {
  q?: string;
  city?: string;
  region?: string;
  is_active?: boolean;
  data_origin?: DataOrigin;
}

export interface HospitalCreatePayload {
  code: string;
  name: string;
  city: string;
  region?: string | null;
  country?: string;
  address?: string | null;
  facility_level?: string | null;
  contact_phone?: string | null;
  contact_email?: string | null;
  notes?: string | null;
}

export type HospitalUpdatePayload = Partial<HospitalCreatePayload>;

export interface SpecialtySummary {
  id: string;
  code: string;
  name: string;
  category: string | null;
  is_active: boolean;
}

export interface SpecialtyDetail extends SpecialtySummary {
  description: string | null;
  created_at: string;
  updated_at: string;
  department_count: number;
}

export interface SpecialtyListParams {
  q?: string;
  category?: string;
  is_active?: boolean;
}

export interface SpecialtyCreatePayload {
  code: string;
  name: string;
  category?: string | null;
  description?: string | null;
}

export type SpecialtyUpdatePayload = Partial<SpecialtyCreatePayload>;

export interface HospitalDepartmentDetail extends DepartmentSummary {
  specialty: SpecialtySummary | null;
  description: string | null;
  is_demo_data: boolean;
  created_at: string;
  updated_at: string;
  active_liaison_count: number;
  resource_count: number;
}

export interface DepartmentListParams {
  q?: string;
  specialty_id?: string;
  is_active?: boolean;
}

export interface DepartmentCreatePayload {
  name: string;
  code?: string | null;
  specialty_id?: string | null;
  description?: string | null;
}

export type DepartmentUpdatePayload = Partial<DepartmentCreatePayload>;

export interface AdminUsersListParams {
  q?: string;
  role?: UserRole;
  is_active?: boolean;
  hospital_id?: string;
  liaisons_only?: boolean;
  include_inactive_assignments?: boolean;
}

export type EditableLiaisonRole = 'REFERRING_LIAISON' | 'RECEIVING_LIAISON';

export interface CreateLiaisonUserPayload {
  email: string;
  full_name: string;
  password: string;
  role: EditableLiaisonRole;
  phone?: string | null;
  primary_hospital_id?: string | null;
  primary_department_id?: string | null;
  create_primary_assignment?: boolean;
}

export interface UpdateLiaisonUserPayload {
  email?: string;
  full_name?: string;
  phone?: string | null;
  role?: EditableLiaisonRole;
}

export interface CreateLiaisonAssignmentPayload {
  hospital_id: string;
  liaison_role: LiaisonRole;
  department_id?: string | null;
  is_primary?: boolean;
}

export interface UpdateLiaisonAssignmentPayload {
  hospital_id?: string;
  department_id?: string | null;
  liaison_role?: LiaisonRole;
  is_primary?: boolean;
  is_active?: boolean;
}

export interface AssignmentListParams {
  is_active?: boolean;
  hospital_id?: string;
}
