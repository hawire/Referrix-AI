import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Edit3,
  Eye,
  Plus,
  Power,
  RefreshCw,
  Search,
  Users,
} from 'lucide-react';
import {
  fetchAdminHospitals,
  fetchAdminUsers,
  updateAdminUserStatus,
} from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import { LiaisonCreateModal } from '../../components/admin/LiaisonCreateModal';
import { LiaisonEditModal } from '../../components/admin/LiaisonEditModal';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { ActiveStatusBadge, UserRoleBadge } from '../../components/common/StatusBadge';
import type { EditableLiaisonRole, HospitalDetail } from '../../types/admin';
import type { UserProfile } from '../../types/auth';

export function LiaisonsManagementPage() {
  const [liaisons, setLiaisons] = useState<UserProfile[]>([]);
  const [hospitals, setHospitals] = useState<HospitalDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  const [searchQuery, setSearchQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState<'all' | EditableLiaisonRole>('all');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [hospitalFilter, setHospitalFilter] = useState('');
  const [includeInactiveAssignments, setIncludeInactiveAssignments] = useState(false);

  const [createOpen, setCreateOpen] = useState(false);
  const [editingLiaison, setEditingLiaison] = useState<UserProfile | null>(null);
  const [statusTarget, setStatusTarget] = useState<UserProfile | null>(null);
  const [statusLoading, setStatusLoading] = useState(false);

  const mountedRef = useRef(false);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    let active = true;
    fetchAdminHospitals()
      .then((list) => {
        if (active) {
          setHospitals(list);
        }
      })
      .catch(() => {
        // Primary user load surfaces fatal auth/network errors cleanly
      });
    return () => {
      active = false;
    };
  }, []);

  const loadLiaisons = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const users = await fetchAdminUsers({
        q: searchQuery.trim() || undefined,
        role: roleFilter === 'all' ? undefined : roleFilter,
        is_active: statusFilter === 'all' ? undefined : statusFilter === 'active',
        hospital_id: hospitalFilter || undefined,
        liaisons_only: true,
        include_inactive_assignments: hospitalFilter ? includeInactiveAssignments : undefined,
      });
      if (seq === requestSeqRef.current) {
        setLiaisons(users);
      }
    } catch (err) {
      if (seq === requestSeqRef.current) {
        setError(extractApiErrorMessage(err, 'Unable to load hospital liaisons.'));
      }
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [searchQuery, roleFilter, statusFilter, hospitalFilter, includeInactiveAssignments]);

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      void loadLiaisons();
      return;
    }
    const timer = window.setTimeout(() => {
      void loadLiaisons();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [loadLiaisons]);

  const handleConfirmStatusChange = async () => {
    if (!statusTarget) {
      return;
    }
    setStatusLoading(true);
    try {
      const updated = await updateAdminUserStatus(statusTarget.id, !statusTarget.is_active);
      setFeedback({
        variant: 'success',
        message: `Account for "${updated.full_name}" is now ${
          updated.is_active ? 'active' : 'deactivated'
        }.`,
      });
      setStatusTarget(null);
      await loadLiaisons();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update liaison account status.'),
      });
      setStatusTarget(null);
    } finally {
      setStatusLoading(false);
    }
  };

  const resetFilters = () => {
    setSearchQuery('');
    setRoleFilter('all');
    setStatusFilter('all');
    setHospitalFilter('');
    setIncludeInactiveAssignments(false);
  };

  const hasFilters = Boolean(
    searchQuery || roleFilter !== 'all' || statusFilter !== 'all' || hospitalFilter
  );

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2.5 py-0.5 text-xs font-medium text-clinical-800">
              <Users className="h-3.5 w-3.5" aria-hidden="true" />
              Hospital Coordinator Directory
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
              Liaison Management
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Provision referring and receiving hospital liaisons, inspect multi-hospital scope, and manage access.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => void loadLiaisons()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <RefreshCw
                className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`}
                aria-hidden="true"
              />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-clinical-800"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Create Liaison Account
            </button>
          </div>
        </div>
      </section>

      {feedback && (
        <FeedbackBanner
          variant={feedback.variant}
          message={feedback.message}
          onDismiss={() => setFeedback(null)}
        />
      )}

      <section
        aria-label="Filter liaisons"
        className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <div className="lg:col-span-2">
            <label htmlFor="liaison-search" className="block text-xs font-medium text-slate-600">
              Search Name or Email
            </label>
            <div className="relative mt-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                id="liaison-search"
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Liaison full name or email..."
                className="block w-full rounded-lg border border-slate-300 py-1.5 pl-9 pr-3 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              />
            </div>
          </div>

          <div>
            <label htmlFor="liaison-role-filter" className="block text-xs font-medium text-slate-600">
              Role
            </label>
            <select
              id="liaison-role-filter"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value as 'all' | EditableLiaisonRole)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="all">All Liaison Roles</option>
              <option value="REFERRING_LIAISON">Referring Liaison</option>
              <option value="RECEIVING_LIAISON">Receiving Liaison</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="liaison-status-filter"
              className="block text-xs font-medium text-slate-600"
            >
              Account Status
            </label>
            <select
              id="liaison-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="all">All Statuses</option>
              <option value="active">Active Only</option>
              <option value="inactive">Inactive Only</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="liaison-hospital-filter"
              className="block text-xs font-medium text-slate-600"
            >
              Assigned Hospital
            </label>
            <div className="mt-1 flex gap-2">
              <select
                id="liaison-hospital-filter"
                value={hospitalFilter}
                onChange={(e) => setHospitalFilter(e.target.value)}
                className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              >
                <option value="">All Hospitals</option>
                {hospitals.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.code} — {h.name}
                  </option>
                ))}
              </select>
              {hasFilters && (
                <button
                  type="button"
                  onClick={resetFilters}
                  className="shrink-0 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        </div>

        {hospitalFilter && (
          <label className="inline-flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={includeInactiveAssignments}
              onChange={(e) => setIncludeInactiveAssignments(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600"
            />
            <span>Include liaisons whose assignment at the selected hospital is inactive</span>
          </label>
        )}
      </section>

      {loading && (
        <div
          role="status"
          className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
        >
          <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
          <span>Loading hospital liaisons...</span>
        </div>
      )}

      {!loading && error && <FeedbackBanner variant="error" message={error} />}

      {!loading && !error && liaisons.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center shadow-sm">
          <Users className="mx-auto h-9 w-9 text-slate-400" aria-hidden="true" />
          <p className="mt-3 text-sm font-semibold text-slate-900">No liaison accounts found</p>
          <p className="mt-1 text-xs text-slate-500">
            {hasFilters
              ? 'Adjust your search query or hospital/role filters.'
              : 'Create a liaison account to assign referring or receiving coordination privileges.'}
          </p>
        </div>
      )}

      {!loading && !error && liaisons.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Liaison</th>
                <th className="px-4 py-3">Role</th>
                <th className="px-4 py-3">Primary Hospital</th>
                <th className="px-4 py-3">Assigned Hospitals</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {liaisons.map((liaison) => {
                const activeAssignments = liaison.liaison_assignments.filter((a) => a.is_active);
                const inactiveCount =
                  liaison.liaison_assignments.length - activeAssignments.length;

                return (
                  <tr key={liaison.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3.5">
                      <Link
                        to={`/admin/liaisons/${liaison.id}`}
                        className="font-semibold text-slate-900 hover:text-clinical-700 hover:underline"
                      >
                        {liaison.full_name}
                      </Link>
                      <p className="mt-0.5 text-xs text-slate-500">{liaison.email}</p>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <UserRoleBadge role={liaison.role} />
                    </td>
                    <td className="px-4 py-3.5 text-xs">
                      {liaison.primary_hospital ? (
                        <div>
                          <p className="font-medium text-slate-800">
                            {liaison.primary_hospital.name}
                          </p>
                          <p className="font-mono text-[11px] text-slate-500">
                            {liaison.primary_hospital.code}
                          </p>
                        </div>
                      ) : (
                        <span className="text-slate-400">Unassigned</span>
                      )}
                    </td>
                    <td className="px-4 py-3.5">
                      {activeAssignments.length === 0 ? (
                        <span className="text-xs text-slate-400">
                          {inactiveCount > 0
                            ? `${inactiveCount} historical`
                            : 'No active assignments'}
                        </span>
                      ) : (
                        <div className="flex flex-wrap gap-1.5">
                          {activeAssignments.map((a) => (
                            <span
                              key={a.id}
                              className={`inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium ${
                                a.is_primary
                                  ? 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20'
                                  : 'bg-slate-100 text-slate-700'
                              }`}
                            >
                              <span className="font-mono">{a.hospital?.code ?? 'HOSP'}</span>
                              {a.department ? `· ${a.department.name}` : ''}
                            </span>
                          ))}
                          {inactiveCount > 0 && (
                            <span className="text-[11px] text-slate-400">
                              +{inactiveCount} inactive
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5">
                      <ActiveStatusBadge isActive={liaison.is_active} />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Link
                          to={`/admin/liaisons/${liaison.id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                          Profile &amp; Assignments
                        </Link>
                        <button
                          type="button"
                          onClick={() => setEditingLiaison(liaison)}
                          className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                        >
                          <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => setStatusTarget(liaison)}
                          className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                            liaison.is_active
                              ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                              : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                          }`}
                        >
                          <Power className="h-3.5 w-3.5" aria-hidden="true" />
                          {liaison.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <LiaisonCreateModal
        isOpen={createOpen}
        hospitals={hospitals}
        onClose={() => setCreateOpen(false)}
        onCreated={(created) => {
          setFeedback({
            variant: 'success',
            message: `Liaison account created for ${created.full_name} (${created.email}).`,
          });
          void loadLiaisons();
        }}
      />

      <LiaisonEditModal
        isOpen={Boolean(editingLiaison)}
        liaison={editingLiaison}
        onClose={() => setEditingLiaison(null)}
        onSaved={(updated) => {
          setFeedback({
            variant: 'success',
            message: `Profile updated for ${updated.full_name}.`,
          });
          void loadLiaisons();
        }}
      />

      <ConfirmDialog
        isOpen={Boolean(statusTarget)}
        title={
          statusTarget?.is_active
            ? `Deactivate "${statusTarget.full_name}"?`
            : `Activate "${statusTarget?.full_name}"?`
        }
        description={
          statusTarget?.is_active
            ? 'Deactivating this account immediately blocks login and authenticated API calls while preserving historical referral and assignment records.'
            : 'Activating this account restores sign-in and authorized hospital access.'
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate Account' : 'Activate Account'}
        variant={statusTarget?.is_active ? 'danger' : 'primary'}
        loading={statusLoading}
        onConfirm={() => void handleConfirmStatusChange()}
        onCancel={() => setStatusTarget(null)}
      />
    </div>
  );
}
