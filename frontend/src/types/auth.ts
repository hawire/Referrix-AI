export type UserRole = 'SUPER_ADMIN' | 'REFERRING_LIAISON' | 'RECEIVING_LIAISON';
export type LiaisonRole = 'REFERRING' | 'RECEIVING';
export type DataOrigin = 'DEMO_SEED' | 'ADMIN_REGISTERED' | 'VERIFIED_OPERATIONAL';

export interface HospitalSummary {
  id: string;
  code: string;
  name: string;
  city: string;
  region: string | null;
  facility_level: string | null;
  is_active: boolean;
  is_demo_seed: boolean;
  data_origin: DataOrigin;
}

export interface DepartmentSummary {
  id: string;
  hospital_id: string;
  specialty_id: string | null;
  name: string;
  code: string | null;
  is_active: boolean;
}

export interface LiaisonAssignment {
  id: string;
  user_id: string;
  hospital_id: string;
  department_id: string | null;
  liaison_role: LiaisonRole;
  is_primary: boolean;
  is_active: boolean;
  assigned_by_user_id?: string | null;
  assigned_at: string;
  created_at?: string | null;
  updated_at?: string | null;
  hospital: HospitalSummary | null;
  department?: DepartmentSummary | null;
}

export interface UserProfile {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  phone: string | null;
  primary_hospital_id: string | null;
  primary_hospital: HospitalSummary | null;
  is_active: boolean;
  last_login_at: string | null;
  created_at: string;
  liaison_assignments: LiaisonAssignment[];
}

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  expires_at: string;
  user: UserProfile;
}

export interface NetworkOverviewStats {
  total_hospitals: number;
  active_hospitals: number;
  demo_seed_hospitals: number;
  total_users: number;
  active_users: number;
  super_admins: number;
  referring_liaisons: number;
  receiving_liaisons: number;
  active_liaison_assignments: number;
  total_audit_events: number;
}

export interface AuditLogEntry {
  id: string;
  actor_user_id: string | null;
  hospital_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  outcome: string;
  details: Record<string, unknown> | null;
  created_at: string;
}

export interface AdminOverviewResponse {
  stats: NetworkOverviewStats;
  hospitals: HospitalSummary[];
  recent_audit_logs: AuditLogEntry[];
}
