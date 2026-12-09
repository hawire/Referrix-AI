import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowRight,
  Building2,
  History,
  RefreshCw,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { fetchAdminOverview } from '../../api/admin';
import { useAuth } from '../../auth/AuthContext';
import type { AdminOverviewResponse } from '../../types/auth';

export function SuperAdminDashboardPage() {
  const { user } = useAuth();
  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminOverview();
      setOverview(data);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Unable to load Super Admin network overview.';
      setError(message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2.5 py-0.5 text-xs font-medium text-clinical-800">
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Super Admin Governance
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
              Hospital Network Overview
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Signed in as <span className="font-medium text-slate-900">{user?.full_name}</span> (
              {user?.email}). All metrics reflect live PostgreSQL records.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadOverview()}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh Overview
          </button>
        </div>
      </section>

      {loading && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
        >
          <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
          <span>Loading hospital network metrics from PostgreSQL...</span>
        </div>
      )}

      {!loading && error && (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-900 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
            <div>
              <p className="font-semibold">Failed to load network overview</p>
              <p className="mt-0.5 text-rose-800">{error}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => void loadOverview()}
            className="inline-flex shrink-0 items-center justify-center rounded-lg bg-rose-700 px-3.5 py-2 text-xs font-semibold text-white hover:bg-rose-800"
          >
            Retry
          </button>
        </div>
      )}

      {!loading && overview && (
        <>
          <section aria-label="Network statistics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Registered Hospitals
              </p>
              <p className="mt-2 text-3xl font-semibold text-slate-900">
                {overview.stats.total_hospitals}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {overview.stats.active_hospitals} active · {overview.stats.demo_seed_hospitals} seeded
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Platform Accounts
              </p>
              <p className="mt-2 text-3xl font-semibold text-slate-900">
                {overview.stats.total_users}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {overview.stats.active_users} active · {overview.stats.super_admins} super admin
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Hospital Liaisons
              </p>
              <p className="mt-2 text-3xl font-semibold text-slate-900">
                {overview.stats.referring_liaisons + overview.stats.receiving_liaisons}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {overview.stats.referring_liaisons} referring · {overview.stats.receiving_liaisons} receiving
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
              <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
                Recorded Audit Events
              </p>
              <p className="mt-2 text-3xl font-semibold text-slate-900">
                {overview.stats.total_audit_events}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {overview.stats.active_liaison_assignments} active hospital assignments
              </p>
            </div>
          </section>

          <section className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <Link
              to="/admin/hospitals"
              className="group rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-colors hover:border-clinical-600/40"
            >
              <div className="flex items-center justify-between">
                <Building2 className="h-5 w-5 text-clinical-700" aria-hidden="true" />
                <span className="rounded-full bg-clinical-50 px-2.5 py-0.5 text-[11px] font-medium text-clinical-800">
                  Manage
                </span>
              </div>
              <h2 className="mt-3 text-sm font-semibold text-slate-900">Hospital Management</h2>
              <p className="mt-1 text-xs text-slate-600">
                Register facilities, departments, specialties, and operational status.
              </p>
              <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-clinical-700 group-hover:underline">
                Manage hospitals <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Link>

            <Link
              to="/admin/liaisons"
              className="group rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-colors hover:border-clinical-600/40"
            >
              <div className="flex items-center justify-between">
                <Users className="h-5 w-5 text-clinical-700" aria-hidden="true" />
                <span className="rounded-full bg-clinical-50 px-2.5 py-0.5 text-[11px] font-medium text-clinical-800">
                  Manage
                </span>
              </div>
              <h2 className="mt-3 text-sm font-semibold text-slate-900">Liaison Management</h2>
              <p className="mt-1 text-xs text-slate-600">
                Provision liaison accounts, hospital assignments, and activation state.
              </p>
              <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-clinical-700 group-hover:underline">
                Manage liaisons <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Link>

            <Link
              to="/admin/activity"
              className="group rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition-colors hover:border-clinical-600/40"
            >
              <div className="flex items-center justify-between">
                <History className="h-5 w-5 text-clinical-700" aria-hidden="true" />
                <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[11px] font-medium text-emerald-800">
                  Live Logs
                </span>
              </div>
              <h2 className="mt-3 text-sm font-semibold text-slate-900">System Activity</h2>
              <p className="mt-1 text-xs text-slate-600">
                Inspect authentication, governance, and security audit trail records.
              </p>
              <span className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-clinical-700 group-hover:underline">
                View activity <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </span>
            </Link>
          </section>

          <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Registered Network Hospitals</h2>
              <p className="mt-1 text-xs text-slate-500">
                Facilities loaded directly from PostgreSQL. Seeded records require operational verification before live clinical routing.
              </p>

              {overview.hospitals.length === 0 ? (
                <div className="mt-4 rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
                  No hospitals are registered in the database yet.
                </div>
              ) : (
                <ul className="mt-4 divide-y divide-slate-100">
                  {overview.hospitals.map((hospital) => (
                    <li key={hospital.id} className="flex items-start justify-between gap-3 py-3">
                      <div>
                        <p className="text-sm font-medium text-slate-900">{hospital.name}</p>
                        <p className="text-xs text-slate-500">
                          {hospital.city}
                          {hospital.region ? `, ${hospital.region}` : ''} · Code:{' '}
                          <span className="font-mono">{hospital.code}</span>
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-700">
                        {hospital.data_origin}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Recent Audit Activity</h2>
              <p className="mt-1 text-xs text-slate-500">
                Most recent security and administrative events recorded by the backend.
              </p>

              {overview.recent_audit_logs.length === 0 ? (
                <div className="mt-4 rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
                  No system activity recorded yet.
                </div>
              ) : (
                <ul className="mt-4 divide-y divide-slate-100">
                  {overview.recent_audit_logs.map((entry) => (
                    <li key={entry.id} className="flex items-start justify-between gap-3 py-3">
                      <div>
                        <p className="font-mono text-xs font-semibold text-slate-900">
                          {entry.action}
                        </p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          Resource: {entry.resource_type} · Outcome: {entry.outcome}
                        </p>
                      </div>
                      <span className="shrink-0 text-[11px] text-slate-400">
                        {new Date(entry.created_at).toLocaleString()}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
