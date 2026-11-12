export type DatabaseHealthStatus = 'connected' | 'unavailable' | 'not_configured';

export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  environment: string;
  phase: string;
  database: DatabaseHealthStatus;
  database_detail?: string | null;
  timestamp: string;
}
