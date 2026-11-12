export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  environment: string;
  phase: string;
  database: string;
  timestamp: string;
}
