import { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Database,
  Layers,
  RefreshCw,
  Server,
  Shield,
} from 'lucide-react';
import { fetchSystemHealth } from '../api/health';
import type { HealthStatus } from '../types/health';

const MILESTONE_SUMMARY = [
  {
    phase: 'Phase 1',
    title: 'Project Architecture & Initialization',
    status: 'Active',
    description: 'FastAPI health endpoint, Vite + React + TypeScript shell, environment templates, and documentation.',
  },
  {
    phase: 'Phase 2',
    title: 'Database & Backend Foundation',
    status: 'Completed',
    description: 'PostgreSQL via Docker, 17 normalized SQLAlchemy 2.x models, Alembic migrations, and 5-hospital seed.',
  },
  {
    phase: 'Phase 3',
    title: 'Authentication & Super Admin',
    status: 'Completed',
    description: 'Argon2id hashing, JWT authentication, RBAC & hospital isolation, and Super Admin governance shell.',
  },
  {
    phase: 'Phase 4–5',
    title: 'Hospital Registry & Liaison Dashboards',
    status: 'Completed',
    description: 'Hospital/department CRUD, liaison account UI, and role-scoped Referring & Receiving workspaces.',
  },
  {
    phase: 'Phase 6–12',
    title: 'OpenAI Extraction & Complete Referral Lifecycle',
    status: 'Active',
    description: 'Conversational intake, OpenAI structured extraction, A4 PDF generation, verified resource matching, submission, alternative routing, appointments, transfers, and notifications.',
  },
];

export function SystemStatusPage() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchSystemHealth();
      setHealth(data);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Unable to reach the Referrix AI backend service.';
      setError(message);
      setHealth(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadHealth();
  }, [loadHealth]);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              Platform Initialization &amp; Health Status
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Live connectivity probe between the React frontend shell and FastAPI backend service.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadHealth()}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-clinical-600 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh Status
          </button>
        </div>

        <div className="mt-6">
          {loading && (
            <div
              role="status"
              aria-live="polite"
              className="flex items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-700"
            >
              <RefreshCw className="h-5 w-5 animate-spin text-clinical-700" aria-hidden="true" />
              <span>Checking backend health endpoint (`/api/v1/health`)...</span>
            </div>
          )}

          {!loading && error && (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="flex items-start gap-3">
                <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
                <div>
                  <p className="font-semibold">Backend Service Unavailable</p>
                  <p className="mt-0.5 text-rose-800">{error}</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => void loadHealth()}
                className="inline-flex shrink-0 items-center justify-center rounded-lg bg-rose-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-800 focus:outline-none focus:ring-2 focus:ring-rose-600"
              >
                Retry Connection
              </button>
            </div>
          )}

          {!loading && health && (
            <div className="space-y-4">
              <div
                role="status"
                className={`flex items-start gap-3 rounded-lg border p-4 text-sm ${
                  health.database === 'connected'
                    ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                    : 'border-amber-200 bg-amber-50 text-amber-900'
                }`}
              >
                {health.database === 'connected' ? (
                  <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" aria-hidden="true" />
                ) : (
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" aria-hidden="true" />
                )}
                <div>
                  <div>
                    <span className="font-semibold">
                      {health.database === 'connected' ? 'Backend & Database Online:' : 'Backend Online (Database Degraded):'}
                    </span>{' '}
                    {health.service} v{health.version} ({health.environment}) responded with status{' '}
                    <span className="font-mono font-semibold uppercase">{health.status}</span>.
                  </div>
                  {health.database_detail && (
                    <p className="mt-1 text-xs opacity-90">{health.database_detail}</p>
                  )}
                </div>
              </div>

              <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                  <dt className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-slate-500">
                    <Server className="h-4 w-4 text-clinical-700" aria-hidden="true" />
                    API Service
                  </dt>
                  <dd className="mt-2 text-sm font-semibold text-slate-900">
                    {health.service} ({health.version})
                  </dd>
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                  <dt className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-slate-500">
                    <Database
                      className={`h-4 w-4 ${
                        health.database === 'connected' ? 'text-emerald-600' : 'text-amber-600'
                      }`}
                      aria-hidden="true"
                    />
                    PostgreSQL Layer
                  </dt>
                  <dd className="mt-2 font-mono text-sm font-semibold text-slate-900">
                    {health.database}
                  </dd>
                </div>

                <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-4">
                  <dt className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-slate-500">
                    <Shield className="h-4 w-4 text-clinical-700" aria-hidden="true" />
                    Current Build Phase
                  </dt>
                  <dd className="mt-2 text-sm font-semibold text-slate-900">{health.phase}</dd>
                </div>
              </dl>
            </div>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <Layers className="h-5 w-5 text-clinical-700" aria-hidden="true" />
          <h2 className="text-lg font-semibold text-slate-900">Incremental Implementation Roadmap</h2>
        </div>
        <p className="mt-1 text-sm text-slate-600">
          Referrix AI is developed incrementally across gated phases. Domain workflows activate only once backed by verified PostgreSQL models and server-side authorization.
        </p>

        <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
          {MILESTONE_SUMMARY.map((item) => (
            <div key={item.phase} className="rounded-lg border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-clinical-700">
                  {item.phase}
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                    item.status === 'Active'
                      ? 'bg-emerald-100 text-emerald-800'
                      : 'bg-slate-100 text-slate-600'
                  }`}
                >
                  {item.status}
                </span>
              </div>
              <h3 className="mt-2 text-sm font-semibold text-slate-900">{item.title}</h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-600">{item.description}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
