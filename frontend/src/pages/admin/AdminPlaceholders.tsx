import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, Building2, History, RefreshCw, Users } from 'lucide-react';
import { fetchAuditLogs } from '../../api/admin';
import type { AuditLogEntry } from '../../types/auth';

interface PlaceholderCardProps {
  title: string;
  phase: string;
  description: string;
  icon: typeof Building2;
}

function AdminPlaceholderSection({ title, phase, description, icon: Icon }: PlaceholderCardProps) {
  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-clinical-50 text-clinical-700">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
              <p className="text-xs font-medium text-clinical-700">Scheduled for {phase}</p>
            </div>
          </div>
          <Link
            to="/admin"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Overview
          </Link>
        </div>

        <div className="mt-6 rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-6">
          <p className="text-sm text-slate-700">{description}</p>
          <p className="mt-2 text-xs text-slate-500">
            This navigation placeholder ensures clean Phase 3 governance routing without fabricated management records.
          </p>
        </div>
      </div>
    </div>
  );
}

export function HospitalManagementPlaceholderPage() {
  return (
    <AdminPlaceholderSection
      title="Hospital Management"
      phase="Phase 4"
      icon={Building2}
      description="Full Super Admin hospital registration, location editing, department/specialty mapping, and activation controls will be unlocked in Phase 4."
    />
  );
}

export function LiaisonManagementPlaceholderPage() {
  return (
    <AdminPlaceholderSection
      title="Liaison Management"
      phase="Phase 4"
      icon={Users}
      description="Super Admin user-management API endpoints are active in Phase 3; the full hospital liaison provisioning and assignment console UI will be built in Phase 4."
    />
  );
}

export function AdminActivityPage() {
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadLogs() {
      try {
        const data = await fetchAuditLogs(25);
        if (active) {
          setLogs(data);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Unable to fetch audit logs.');
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    void loadLogs();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-clinical-50 text-clinical-700">
              <History className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-xl font-semibold text-slate-900">System Activity &amp; Audit Logs</h1>
              <p className="text-xs text-slate-500">Live read-only feed from PostgreSQL `audit_logs`</p>
            </div>
          </div>
          <Link
            to="/admin"
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Overview
          </Link>
        </div>

        <div className="mt-6">
          {loading && (
            <div role="status" className="flex items-center gap-2 text-sm text-slate-600">
              <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
              <span>Loading audit logs...</span>
            </div>
          )}

          {!loading && error && (
            <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900">
              {error}
            </div>
          )}

          {!loading && !error && logs.length === 0 && (
            <div className="rounded-lg border border-dashed border-slate-300 p-6 text-center text-sm text-slate-500">
              No audit log entries recorded yet.
            </div>
          )}

          {!loading && !error && logs.length > 0 && (
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-500">
                  <tr>
                    <th className="px-3 py-2 font-semibold">Timestamp</th>
                    <th className="px-3 py-2 font-semibold">Action</th>
                    <th className="px-3 py-2 font-semibold">Resource</th>
                    <th className="px-3 py-2 font-semibold">Outcome</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {logs.map((entry) => (
                    <tr key={entry.id}>
                      <td className="whitespace-nowrap px-3 py-2.5 text-slate-500">
                        {new Date(entry.created_at).toLocaleString()}
                      </td>
                      <td className="px-3 py-2.5 font-mono font-semibold text-slate-900">
                        {entry.action}
                      </td>
                      <td className="px-3 py-2.5 text-slate-700">{entry.resource_type}</td>
                      <td className="px-3 py-2.5">
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 font-medium text-slate-700">
                          {entry.outcome}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
