import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  Building2,
  Edit3,
  Layers,
  Mail,
  MapPin,
  Phone,
  Plus,
  Power,
  RefreshCw,
  Search,
  Stethoscope,
} from 'lucide-react';
import {
  fetchAdminHospitalDetail,
  fetchAdminSpecialties,
  fetchHospitalDepartments,
  updateAdminHospitalStatus,
  updateHospitalDepartmentStatus,
} from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import { DepartmentFormModal } from '../../components/admin/DepartmentFormModal';
import { HospitalFormModal } from '../../components/admin/HospitalFormModal';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { ActiveStatusBadge, DataOriginBadge } from '../../components/common/StatusBadge';
import type {
  HospitalDepartmentDetail,
  HospitalDetail,
  SpecialtyDetail,
} from '../../types/admin';

export function HospitalDetailPage() {
  const { hospitalId = '' } = useParams<{ hospitalId: string }>();

  const [hospital, setHospital] = useState<HospitalDetail | null>(null);
  const [specialties, setSpecialties] = useState<SpecialtyDetail[]>([]);
  const [departments, setDepartments] = useState<HospitalDepartmentDetail[]>([]);

  const [loadingPage, setLoadingPage] = useState(true);
  const [loadingDepartments, setLoadingDepartments] = useState(false);
  const [pageError, setPageError] = useState<string | null>(null);
  const [deptError, setDeptError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  const [deptSearch, setDeptSearch] = useState('');
  const [specialtyFilter, setSpecialtyFilter] = useState('');
  const [deptStatusFilter, setDeptStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');

  const [editHospitalOpen, setEditHospitalOpen] = useState(false);
  const [confirmHospitalStatusOpen, setConfirmHospitalStatusOpen] = useState(false);
  const [hospitalStatusLoading, setHospitalStatusLoading] = useState(false);

  const [deptModalOpen, setDeptModalOpen] = useState(false);
  const [editingDepartment, setEditingDepartment] = useState<HospitalDepartmentDetail | null>(null);
  const [deptStatusTarget, setDeptStatusTarget] = useState<HospitalDepartmentDetail | null>(null);
  const [deptStatusLoading, setDeptStatusLoading] = useState(false);

  const mountedRef = useRef(false);
  const deptSeqRef = useRef(0);

  const loadHeaderAndSpecialties = useCallback(async () => {
    if (!hospitalId) {
      return;
    }
    setLoadingPage(true);
    setPageError(null);
    try {
      const [hospData, specData, deptData] = await Promise.all([
        fetchAdminHospitalDetail(hospitalId),
        fetchAdminSpecialties(),
        fetchHospitalDepartments(hospitalId),
      ]);
      setHospital(hospData);
      setSpecialties(specData);
      setDepartments(deptData);
    } catch (err) {
      setPageError(extractApiErrorMessage(err, 'Unable to load hospital details.'));
    } finally {
      setLoadingPage(false);
    }
  }, [hospitalId]);

  const loadDepartmentsOnly = useCallback(async () => {
    if (!hospitalId) {
      return;
    }
    const seq = ++deptSeqRef.current;
    setLoadingDepartments(true);
    setDeptError(null);
    try {
      const data = await fetchHospitalDepartments(hospitalId, {
        q: deptSearch.trim() || undefined,
        specialty_id: specialtyFilter || undefined,
        is_active: deptStatusFilter === 'all' ? undefined : deptStatusFilter === 'active',
      });
      if (seq === deptSeqRef.current) {
        setDepartments(data);
      }
    } catch (err) {
      if (seq === deptSeqRef.current) {
        setDeptError(extractApiErrorMessage(err, 'Unable to load hospital departments.'));
      }
    } finally {
      if (seq === deptSeqRef.current) {
        setLoadingDepartments(false);
      }
    }
  }, [hospitalId, deptSearch, specialtyFilter, deptStatusFilter]);

  useEffect(() => {
    mountedRef.current = false;
    void loadHeaderAndSpecialties();
  }, [loadHeaderAndSpecialties]);

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      return;
    }
    const timer = window.setTimeout(() => {
      void loadDepartmentsOnly();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [loadDepartmentsOnly]);

  const refreshHospitalCounts = async () => {
    if (!hospitalId) {
      return;
    }
    try {
      const latest = await fetchAdminHospitalDetail(hospitalId);
      setHospital(latest);
    } catch {
      // Keep existing hospital header if refresh fails silently after dept save
    }
  };

  const handleConfirmHospitalStatus = async () => {
    if (!hospital) {
      return;
    }
    setHospitalStatusLoading(true);
    try {
      const updated = await updateAdminHospitalStatus(hospital.id, !hospital.is_active);
      setHospital(updated);
      setFeedback({
        variant: 'success',
        message: `Hospital "${updated.name}" is now ${updated.is_active ? 'active' : 'inactive'}.`,
      });
      setConfirmHospitalStatusOpen(false);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update hospital status.'),
      });
      setConfirmHospitalStatusOpen(false);
    } finally {
      setHospitalStatusLoading(false);
    }
  };

  const handleDepartmentSaved = (saved: HospitalDepartmentDetail, mode: 'create' | 'edit') => {
    setFeedback({
      variant: 'success',
      message:
        mode === 'create'
          ? `Department "${saved.name}" added to ${hospital?.name ?? 'hospital'}.`
          : `Department "${saved.name}" updated.`,
    });
    void loadDepartmentsOnly();
    void refreshHospitalCounts();
  };

  const handleConfirmDepartmentStatus = async () => {
    if (!deptStatusTarget || !hospitalId) {
      return;
    }
    setDeptStatusLoading(true);
    try {
      const updated = await updateHospitalDepartmentStatus(
        hospitalId,
        deptStatusTarget.id,
        !deptStatusTarget.is_active
      );
      setFeedback({
        variant: 'success',
        message: `Department "${updated.name}" ${updated.is_active ? 'activated' : 'deactivated'}.`,
      });
      setDeptStatusTarget(null);
      await loadDepartmentsOnly();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update department status.'),
      });
      setDeptStatusTarget(null);
    } finally {
      setDeptStatusLoading(false);
    }
  };

  if (loadingPage) {
    return (
      <div
        role="status"
        className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
      >
        <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
        <span>Loading hospital profile and departments...</span>
      </div>
    );
  }

  if (pageError || !hospital) {
    return (
      <div className="space-y-4">
        <Link
          to="/admin/hospitals"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-clinical-700 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Hospitals
        </Link>
        <FeedbackBanner
          variant="error"
          message={pageError ?? 'Requested hospital could not be found.'}
        />
      </div>
    );
  }

  const hasDeptFilters = Boolean(deptSearch || specialtyFilter || deptStatusFilter !== 'all');

  return (
    <div className="space-y-6">
      <div>
        <Link
          to="/admin/hospitals"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-clinical-700 hover:underline"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to Hospitals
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
              <span className="inline-flex items-center gap-1 rounded-md bg-slate-100 px-2 py-0.5 font-mono text-xs font-semibold text-slate-700">
                <Building2 className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
                {hospital.code}
              </span>
              <ActiveStatusBadge isActive={hospital.is_active} />
              <DataOriginBadge origin={hospital.data_origin} />
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
              {hospital.name}
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              {hospital.facility_level ?? 'Registered Referral Network Facility'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setEditHospitalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              <Edit3 className="h-4 w-4" aria-hidden="true" />
              Edit Hospital
            </button>
            <button
              type="button"
              onClick={() => setConfirmHospitalStatusOpen(true)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold ${
                hospital.is_active
                  ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                  : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
              }`}
            >
              <Power className="h-4 w-4" aria-hidden="true" />
              {hospital.is_active ? 'Deactivate Hospital' : 'Activate Hospital'}
            </button>
          </div>
        </div>

        <div className="mt-6 grid grid-cols-1 gap-4 border-t border-slate-100 pt-5 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg bg-slate-50 p-4">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <MapPin className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              Location
            </div>
            <p className="mt-1.5 text-sm font-semibold text-slate-900">
              {hospital.city}
              {hospital.region ? `, ${hospital.region}` : ''}
            </p>
            <p className="mt-0.5 text-xs text-slate-500">
              {hospital.address ? `${hospital.address} · ` : ''}
              {hospital.country}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-4">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <Phone className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              Contact Channels
            </div>
            <p className="mt-1.5 text-sm font-medium text-slate-900">
              {hospital.contact_phone ?? 'No phone listed'}
            </p>
            <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-600">
              <Mail className="h-3 w-3 shrink-0 text-slate-400" aria-hidden="true" />
              {hospital.contact_email ?? 'No email listed'}
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-medium text-slate-500">Operational Capacity</p>
            <p className="mt-1.5 text-2xl font-semibold text-slate-900">
              {hospital.department_count}
            </p>
            <p className="mt-0.5 text-xs text-slate-500">
              Departments · {hospital.active_liaison_count} active liaisons
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-4">
            <p className="text-xs font-medium text-slate-500">Record Notes</p>
            <p className="mt-1.5 line-clamp-3 text-xs text-slate-700">
              {hospital.notes ?? 'No operational notes recorded.'}
            </p>
          </div>
        </div>
      </section>

      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <Layers className="h-5 w-5 text-clinical-700" aria-hidden="true" />
              <h2 className="text-lg font-semibold text-slate-900">Hospital Departments</h2>
            </div>
            <p className="mt-0.5 text-xs text-slate-500">
              Manage operational units within {hospital.name} and associate canonical specialties.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/admin/specialties"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Stethoscope className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              Manage Specialties
            </Link>
            <button
              type="button"
              onClick={() => {
                setEditingDepartment(null);
                setDeptModalOpen(true);
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800"
            >
              <Plus className="h-4 w-4" aria-hidden="true" />
              Add Department
            </button>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-4">
          <div className="sm:col-span-2">
            <label htmlFor="dept-search" className="block text-xs font-medium text-slate-600">
              Search Departments
            </label>
            <div className="relative mt-1">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                aria-hidden="true"
              />
              <input
                id="dept-search"
                type="text"
                value={deptSearch}
                onChange={(e) => setDeptSearch(e.target.value)}
                placeholder="Department name, code, or specialty..."
                className="block w-full rounded-lg border border-slate-300 bg-white py-1.5 pl-9 pr-3 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              />
            </div>
          </div>

          <div>
            <label htmlFor="dept-specialty-filter" className="block text-xs font-medium text-slate-600">
              Specialty
            </label>
            <select
              id="dept-specialty-filter"
              value={specialtyFilter}
              onChange={(e) => setSpecialtyFilter(e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="">All Specialties</option>
              {specialties.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="dept-status-filter" className="block text-xs font-medium text-slate-600">
              Status
            </label>
            <div className="mt-1 flex gap-2">
              <select
                id="dept-status-filter"
                value={deptStatusFilter}
                onChange={(e) =>
                  setDeptStatusFilter(e.target.value as 'all' | 'active' | 'inactive')
                }
                className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              >
                <option value="all">All Statuses</option>
                <option value="active">Active Only</option>
                <option value="inactive">Inactive Only</option>
              </select>
              {hasDeptFilters && (
                <button
                  type="button"
                  onClick={() => {
                    setDeptSearch('');
                    setSpecialtyFilter('');
                    setDeptStatusFilter('all');
                  }}
                  className="shrink-0 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  Reset
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="mt-4">
          {loadingDepartments && (
            <div role="status" className="flex items-center gap-2 py-6 text-sm text-slate-600">
              <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
              <span>Refreshing departments...</span>
            </div>
          )}

          {!loadingDepartments && deptError && <FeedbackBanner variant="error" message={deptError} />}

          {!loadingDepartments && !deptError && departments.length === 0 && (
            <div className="rounded-lg border border-dashed border-slate-300 p-8 text-center">
              <Layers className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
              <p className="mt-2 text-sm font-medium text-slate-900">
                No departments found for this hospital
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {hasDeptFilters
                  ? 'Clear filters or register a matching department.'
                  : 'Create the first clinical department to assign liaisons and capacity.'}
              </p>
            </div>
          )}

          {!loadingDepartments && !deptError && departments.length > 0 && (
            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Department</th>
                    <th className="px-4 py-3">Code</th>
                    <th className="px-4 py-3">Canonical Specialty</th>
                    <th className="px-4 py-3">Liaisons</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {departments.map((dept) => (
                    <tr key={dept.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3">
                        <p className="font-medium text-slate-900">{dept.name}</p>
                        {dept.description && (
                          <p className="mt-0.5 line-clamp-1 text-xs text-slate-500">
                            {dept.description}
                          </p>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-600">
                        {dept.code ?? '—'}
                      </td>
                      <td className="px-4 py-3 text-xs">
                        {dept.specialty ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-medium text-slate-800">{dept.specialty.name}</span>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
                              {dept.specialty.code}
                            </span>
                            {!dept.specialty.is_active && (
                              <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-600/20">
                                Specialty Inactive
                              </span>
                            )}
                          </div>
                        ) : (
                          <span className="text-slate-400">Unassigned</span>
                        )}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-xs font-medium text-slate-700">
                        {dept.active_liaison_count}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3">
                        <ActiveStatusBadge isActive={dept.is_active} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingDepartment(dept);
                              setDeptModalOpen(true);
                            }}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeptStatusTarget(dept)}
                            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                              dept.is_active
                                ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                                : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                            }`}
                          >
                            <Power className="h-3.5 w-3.5" aria-hidden="true" />
                            {dept.is_active ? 'Deactivate' : 'Activate'}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>

      <HospitalFormModal
        isOpen={editHospitalOpen}
        hospital={hospital}
        onClose={() => setEditHospitalOpen(false)}
        onSaved={(updated) => {
          setHospital(updated);
          setFeedback({
            variant: 'success',
            message: `Hospital "${updated.name}" details updated.`,
          });
        }}
      />

      <DepartmentFormModal
        isOpen={deptModalOpen}
        hospitalId={hospital.id}
        department={editingDepartment}
        specialties={specialties}
        onClose={() => setDeptModalOpen(false)}
        onSaved={handleDepartmentSaved}
      />

      <ConfirmDialog
        isOpen={confirmHospitalStatusOpen}
        title={
          hospital.is_active
            ? `Deactivate "${hospital.name}"?`
            : `Activate "${hospital.name}"?`
        }
        description={
          hospital.is_active
            ? 'Deactivating this hospital revokes active liaison scope and blocks new active liaison assignments until reactivated. Historical data remains intact.'
            : 'Reactivating this hospital restores it to active network operations.'
        }
        confirmLabel={hospital.is_active ? 'Deactivate Hospital' : 'Activate Hospital'}
        variant={hospital.is_active ? 'danger' : 'primary'}
        loading={hospitalStatusLoading}
        onConfirm={() => void handleConfirmHospitalStatus()}
        onCancel={() => setConfirmHospitalStatusOpen(false)}
      />

      <ConfirmDialog
        isOpen={Boolean(deptStatusTarget)}
        title={
          deptStatusTarget?.is_active
            ? `Deactivate "${deptStatusTarget.name}"?`
            : `Activate "${deptStatusTarget?.name}"?`
        }
        description={
          deptStatusTarget?.is_active
            ? 'Inactive departments cannot receive new or updated active liaison assignments, while existing historical records are preserved.'
            : 'Activating this department allows liaisons and resources to be assigned to it.'
        }
        confirmLabel={deptStatusTarget?.is_active ? 'Deactivate Department' : 'Activate Department'}
        variant={deptStatusTarget?.is_active ? 'danger' : 'primary'}
        loading={deptStatusLoading}
        onConfirm={() => void handleConfirmDepartmentStatus()}
        onCancel={() => setDeptStatusTarget(null)}
      />
    </div>
  );
}
