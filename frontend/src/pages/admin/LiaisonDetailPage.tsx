import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Building2,
  Edit3,
  History,
  Mail,
  Phone,
  Plus,
  Power,
  RefreshCw,
  Star,
} from 'lucide-react';
import {
  assignUserPrimaryHospital,
  fetchAdminHospitals,
  fetchAdminUserDetail,
  fetchUserAssignments,
  updateAdminUserStatus,
  updateAssignmentStatus,
  updateLiaisonAssignment,
} from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import { AssignmentFormModal } from '../../components/admin/AssignmentFormModal';
import { LiaisonEditModal } from '../../components/admin/LiaisonEditModal';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import {
  ActiveStatusBadge,
  LiaisonRoleBadge,
  PrimaryBadge,
  UserRoleBadge,
} from '../../components/common/StatusBadge';
import type { HospitalDetail } from '../../types/admin';
import type { LiaisonAssignment, UserProfile } from '../../types/auth';

export function LiaisonDetailPage() {
  const { userId = '' } = useParams<{ userId: string }>();

  const [liaison, setLiaison] = useState<UserProfile | null>(null);
  const [assignments, setAssignments] = useState<LiaisonAssignment[]>([]);
  const [hospitals, setHospitals] = useState<HospitalDetail[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  const [assignmentStatusFilter, setAssignmentStatusFilter] = useState<
    'all' | 'active' | 'inactive'
  >('all');
  const [assignmentHospitalFilter, setAssignmentHospitalFilter] = useState('');

  const [editProfileOpen, setEditProfileOpen] = useState(false);
  const [confirmUserStatusOpen, setConfirmUserStatusOpen] = useState(false);
  const [userStatusLoading, setUserStatusLoading] = useState(false);

  const [primaryHospitalSelection, setPrimaryHospitalSelection] = useState('');
  const [updatingPrimaryHospital, setUpdatingPrimaryHospital] = useState(false);

  const [assignModalOpen, setAssignModalOpen] = useState(false);
  const [editingAssignment, setEditingAssignment] = useState<LiaisonAssignment | null>(null);
  const [assignmentStatusTarget, setAssignmentStatusTarget] =
    useState<LiaisonAssignment | null>(null);
  const [assignmentActionLoading, setAssignmentActionLoading] = useState(false);

  const loadAll = useCallback(async () => {
    if (!userId) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [userData, assignData, hospData] = await Promise.all([
        fetchAdminUserDetail(userId),
        fetchUserAssignments(userId),
        fetchAdminHospitals(),
      ]);
      setLiaison(userData);
      setPrimaryHospitalSelection(userData.primary_hospital_id ?? '');
      setAssignments(assignData);
      setHospitals(hospData);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to load liaison details.'));
    } finally {
      setLoading(false);
    }
  }, [userId]);

  const refreshProfileAndAssignments = useCallback(async () => {
    if (!userId) {
      return;
    }
    try {
      const [userData, assignData] = await Promise.all([
        fetchAdminUserDetail(userId),
        fetchUserAssignments(userId),
      ]);
      setLiaison(userData);
      setPrimaryHospitalSelection(userData.primary_hospital_id ?? '');
      setAssignments(assignData);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to refresh assignment state.'),
      });
    }
  }, [userId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const activeHospitals = useMemo(() => hospitals.filter((h) => h.is_active), [hospitals]);

  const filteredAssignments = useMemo(() => {
    return assignments.filter((item) => {
      if (assignmentStatusFilter === 'active' && !item.is_active) {
        return false;
      }
      if (assignmentStatusFilter === 'inactive' && item.is_active) {
        return false;
      }
      if (assignmentHospitalFilter && item.hospital_id !== assignmentHospitalFilter) {
        return false;
      }
      return true;
    });
  }, [assignments, assignmentStatusFilter, assignmentHospitalFilter]);

  const handleConfirmUserStatus = async () => {
    if (!liaison) {
      return;
    }
    setUserStatusLoading(true);
    try {
      const updated = await updateAdminUserStatus(liaison.id, !liaison.is_active);
      setLiaison(updated);
      setFeedback({
        variant: 'success',
        message: `Account for "${updated.full_name}" is now ${
          updated.is_active ? 'active' : 'deactivated'
        }.`,
      });
      setConfirmUserStatusOpen(false);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update liaison account status.'),
      });
      setConfirmUserStatusOpen(false);
    } finally {
      setUserStatusLoading(false);
    }
  };

  const handleApplyPrimaryHospital = async () => {
    if (!liaison) {
      return;
    }
    setUpdatingPrimaryHospital(true);
    try {
      const targetHospitalId = primaryHospitalSelection || null;
      await assignUserPrimaryHospital(liaison.id, targetHospitalId);
      setFeedback({
        variant: 'success',
        message: targetHospitalId
          ? 'Primary hospital updated and synchronized across assignments.'
          : 'Primary hospital association cleared.',
      });
      await refreshProfileAndAssignments();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update primary hospital.'),
      });
    } finally {
      setUpdatingPrimaryHospital(false);
    }
  };

  const handleSetAssignmentPrimary = async (assignment: LiaisonAssignment) => {
    setAssignmentActionLoading(true);
    try {
      await updateLiaisonAssignment(assignment.id, { is_primary: true });
      setFeedback({
        variant: 'success',
        message: `${assignment.hospital?.name ?? 'Hospital'} set as primary assignment.`,
      });
      await refreshProfileAndAssignments();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to designate primary assignment.'),
      });
    } finally {
      setAssignmentActionLoading(false);
    }
  };

  const handleToggleAssignmentStatus = async (assignment: LiaisonAssignment) => {
    setAssignmentActionLoading(true);
    try {
      const nextActive = !assignment.is_active;
      const updated = await updateAssignmentStatus(assignment.id, nextActive);
      setFeedback({
        variant: 'success',
        message: `Assignment at ${updated.hospital?.name ?? 'hospital'} ${
          updated.is_active ? 'activated' : 'deactivated'
        }.`,
      });
      setAssignmentStatusTarget(null);
      await refreshProfileAndAssignments();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update assignment status.'),
      });
      setAssignmentStatusTarget(null);
    } finally {
      setAssignmentActionLoading(false);
    }
  };

  if (loading) {
    return (
      <div
        role="status"
        className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
      >
        <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
        <span>Loading liaison profile and assignment history...</span>
      </div>
    );
  }

  if (error || !liaison) {
    return (
      <div className="space-y-4">
        <Link
          to="/admin/liaisons"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-clinical-700 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Liaisons
        </Link>
        <FeedbackBanner variant="error" message={error ?? 'Liaison account not found.'} />
      </div>
    );
  }

  const isSuperAdminAccount = liaison.role === 'SUPER_ADMIN';

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/admin/liaisons"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-clinical-700 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Liaisons
        </Link>
      </div>

      {feedback && (
        <FeedbackBanner
          variant={feedback.variant}
          message={feedback.message}
          onDismiss={() => setFeedback(null)}
        />
      )}

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <UserRoleBadge role={liaison.role} />
              <ActiveStatusBadge isActive={liaison.is_active} />
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
              {liaison.full_name}
            </h1>
            <div className="mt-1.5 flex flex-wrap items-center gap-4 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1">
                <Mail className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                {liaison.email}
              </span>
              <span className="inline-flex items-center gap-1">
                <Phone className="h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
                {liaison.phone ?? 'No phone listed'}
              </span>
            </div>
          </div>

          {!isSuperAdminAccount && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setEditProfileOpen(true)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                <Edit3 className="h-4 w-4" aria-hidden="true" />
                Edit Profile &amp; Role
              </button>
              <button
                type="button"
                onClick={() => setConfirmUserStatusOpen(true)}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold ${
                  liaison.is_active
                    ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                    : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                }`}
              >
                <Power className="h-4 w-4" aria-hidden="true" />
                {liaison.is_active ? 'Deactivate Account' : 'Activate Account'}
              </button>
            </div>
          )}
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 border-t border-slate-100 pt-5 lg:grid-cols-3">
          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-medium text-slate-500">Current Primary Hospital</p>
            {liaison.primary_hospital ? (
              <div className="mt-1.5">
                <p className="text-sm font-semibold text-slate-900">
                  {liaison.primary_hospital.name}
                </p>
                <p className="font-mono text-xs text-slate-500">{liaison.primary_hospital.code}</p>
              </div>
            ) : (
              <p className="mt-1.5 text-sm text-slate-500">No primary hospital assigned</p>
            )}
          </div>

          {!isSuperAdminAccount && (
            <div className="rounded-lg bg-slate-50 p-4">
              <label
                htmlFor="quick-primary-hospital"
                className="block text-xs font-medium text-slate-600"
              >
                Set Primary Hospital (Active Hospitals)
              </label>
              <div className="mt-1.5 flex gap-2">
                <select
                  id="quick-primary-hospital"
                  value={primaryHospitalSelection}
                  onChange={(e) => setPrimaryHospitalSelection(e.target.value)}
                  className="block w-full rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                >
                  <option value="">Clear primary hospital</option>
                  {activeHospitals.map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.code} — {h.name}
                    </option>
                  ))}
                  {liaison.primary_hospital && !liaison.primary_hospital.is_active && (
                    <option value={liaison.primary_hospital.id} disabled>
                      {liaison.primary_hospital.code} — {liaison.primary_hospital.name} (Inactive)
                    </option>
                  )}
                </select>
                <button
                  type="button"
                  onClick={() => void handleApplyPrimaryHospital()}
                  disabled={
                    updatingPrimaryHospital ||
                    primaryHospitalSelection === (liaison.primary_hospital_id ?? '')
                  }
                  className="shrink-0 rounded-lg bg-clinical-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-50"
                >
                  {updatingPrimaryHospital ? 'Saving...' : 'Update'}
                </button>
              </div>
            </div>
          )}

          <div className="rounded-lg bg-slate-50 p-4 text-xs text-slate-600">
            <p className="font-medium text-slate-500">Account Audit Metadata</p>
            <p className="mt-1.5">
              Created: <span className="font-medium text-slate-800">{new Date(liaison.created_at).toLocaleString()}</span>
            </p>
            <p className="mt-0.5">
              Last Login:{' '}
              <span className="font-medium text-slate-800">
                {liaison.last_login_at
                  ? new Date(liaison.last_login_at).toLocaleString()
                  : 'Never signed in'}
              </span>
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Building2 className="h-5 w-5 text-clinical-700" aria-hidden="true" />
              <h2 className="text-lg font-semibold text-slate-900">
                Hospital Assignments &amp; History
              </h2>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              Manage active multi-hospital assignments and review historical deactivated records.
            </p>
          </div>
          {!isSuperAdminAccount && (
            <button
              type="button"
              onClick={() => {
                setEditingAssignment(null);
                setAssignModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Assign Hospital
            </button>
          )}
        </div>

        <div className="mt-5 flex flex-col gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Filter assignment status">
            {(
              [
                ['all', `All History (${assignments.length})`],
                ['active', `Active (${assignments.filter((a) => a.is_active).length})`],
                ['inactive', `Inactive (${assignments.filter((a) => !a.is_active).length})`],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => setAssignmentStatusFilter(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
                  assignmentStatusFilter === key
                    ? 'bg-clinical-700 text-white'
                    : 'border border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="sm:w-64">
            <label htmlFor="assign-history-hospital" className="sr-only">
              Filter assignments by hospital
            </label>
            <select
              id="assign-history-hospital"
              value={assignmentHospitalFilter}
              onChange={(e) => setAssignmentHospitalFilter(e.target.value)}
              className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="">All Assigned Hospitals</option>
              {hospitals.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.code} — {h.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="mt-4">
          {filteredAssignments.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 p-8 text-center">
              <History className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
              <p className="mt-2 text-sm font-medium text-slate-900">
                No hospital assignments match this view
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Assign this liaison to one or more active hospitals to enable referral access.
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Hospital</th>
                    <th className="px-4 py-3">Department</th>
                    <th className="px-4 py-3">Responsibility</th>
                    <th className="px-4 py-3">Designation</th>
                    <th className="px-4 py-3">Status &amp; Assigned</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredAssignments.map((item) => {
                    const hospitalInactive = item.hospital ? !item.hospital.is_active : false;
                    const deptInactive = item.department ? !item.department.is_active : false;
                    const reactivateBlocked = !item.is_active && (hospitalInactive || deptInactive);

                    return (
                      <tr key={item.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          <p className="font-medium text-slate-900">
                            {item.hospital?.name ?? item.hospital_id}
                          </p>
                          <div className="mt-0.5 flex items-center gap-1.5">
                            <span className="font-mono text-xs text-slate-500">
                              {item.hospital?.code ?? '—'}
                            </span>
                            {hospitalInactive && (
                              <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-600/20">
                                Hospital Inactive
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-4 py-3 text-xs">
                          {item.department ? (
                            <div>
                              <span className="font-medium text-slate-800">
                                {item.department.name}
                              </span>
                              {item.department.code && (
                                <span className="ml-1 font-mono text-slate-500">
                                  ({item.department.code})
                                </span>
                              )}
                              {deptInactive && (
                                <span className="ml-1.5 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 ring-1 ring-amber-600/20">
                                  Dept Inactive
                                </span>
                              )}
                            </div>
                          ) : (
                            <span className="text-slate-400">Hospital-wide</span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <LiaisonRoleBadge role={item.liaison_role} />
                        </td>
                        <td className="whitespace-nowrap px-4 py-3">
                          <PrimaryBadge isPrimary={item.is_primary} />
                        </td>
                        <td className="px-4 py-3 text-xs">
                          <ActiveStatusBadge isActive={item.is_active} />
                          <p className="mt-1 text-[11px] text-slate-500">
                            {new Date(item.assigned_at).toLocaleDateString()}
                          </p>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 text-right">
                          {!isSuperAdminAccount && (
                            <div className="inline-flex items-center gap-1.5">
                              {item.is_active && !item.is_primary && (
                                <button
                                  type="button"
                                  disabled={assignmentActionLoading}
                                  onClick={() => void handleSetAssignmentPrimary(item)}
                                  className="inline-flex items-center gap-1 rounded-md border border-clinical-600/30 bg-clinical-50 px-2.5 py-1 text-xs font-medium text-clinical-800 hover:bg-clinical-100 disabled:opacity-50"
                                >
                                  <Star className="h-3.5 w-3.5" aria-hidden="true" />
                                  Set Primary
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => {
                                  setEditingAssignment(item);
                                  setAssignModalOpen(true);
                                }}
                                className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                              >
                                <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                                Edit
                              </button>
                              {item.is_active ? (
                                <button
                                  type="button"
                                  disabled={assignmentActionLoading}
                                  onClick={() => setAssignmentStatusTarget(item)}
                                  className="inline-flex items-center gap-1 rounded-md border border-rose-200 bg-rose-50 px-2.5 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100 disabled:opacity-50"
                                >
                                  <Power className="h-3.5 w-3.5" aria-hidden="true" />
                                  Deactivate
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  disabled={assignmentActionLoading || reactivateBlocked}
                                  title={
                                    reactivateBlocked
                                      ? 'Cannot reactivate while assigned hospital or department is inactive.'
                                      : undefined
                                  }
                                  onClick={() => void handleToggleAssignmentStatus(item)}
                                  className="inline-flex items-center gap-1 rounded-md border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-50"
                                >
                                  <Power className="h-3.5 w-3.5" aria-hidden="true" />
                                  Activate
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <LiaisonEditModal
        isOpen={editProfileOpen}
        liaison={liaison}
        onClose={() => setEditProfileOpen(false)}
        onSaved={(updated) => {
          setLiaison(updated);
          setFeedback({
            variant: 'success',
            message: `Profile updated for ${updated.full_name}.`,
          });
        }}
      />

      <AssignmentFormModal
        isOpen={assignModalOpen}
        userId={liaison.id}
        userRole={liaison.role}
        assignment={editingAssignment}
        hospitals={hospitals}
        onClose={() => setAssignModalOpen(false)}
        onSaved={(saved, mode) => {
          setFeedback({
            variant: 'success',
            message:
              mode === 'create'
                ? `Assigned to ${saved.hospital?.name ?? 'hospital'}.`
                : `Assignment updated for ${saved.hospital?.name ?? 'hospital'}.`,
          });
          void refreshProfileAndAssignments();
        }}
      />

      <ConfirmDialog
        isOpen={confirmUserStatusOpen}
        title={
          liaison.is_active
            ? `Deactivate "${liaison.full_name}"?`
            : `Activate "${liaison.full_name}"?`
        }
        description={
          liaison.is_active
            ? 'Deactivating this liaison blocks authentication and active workflow access while preserving all audit logs and assignments.'
            : 'Activating this account restores access to assigned hospitals.'
        }
        confirmLabel={liaison.is_active ? 'Deactivate Account' : 'Activate Account'}
        variant={liaison.is_active ? 'danger' : 'primary'}
        loading={userStatusLoading}
        onConfirm={() => void handleConfirmUserStatus()}
        onCancel={() => setConfirmUserStatusOpen(false)}
      />

      <ConfirmDialog
        isOpen={Boolean(assignmentStatusTarget)}
        title={`Deactivate assignment at "${
          assignmentStatusTarget?.hospital?.name ?? 'this hospital'
        }"?`}
        description="Deactivating revokes liaison scope at this hospital and clears primary designation if active, while keeping the historical record intact."
        confirmLabel="Deactivate Assignment"
        variant="danger"
        loading={assignmentActionLoading}
        onConfirm={() => {
          if (assignmentStatusTarget) {
            void handleToggleAssignmentStatus(assignmentStatusTarget);
          }
        }}
        onCancel={() => setAssignmentStatusTarget(null)}
      />
    </div>
  );
}
