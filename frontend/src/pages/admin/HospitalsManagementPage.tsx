import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Building2,
  Edit3,
  Eye,
  Plus,
  Power,
  RefreshCw,
  Search,
  Stethoscope,
} from 'lucide-react';
import { fetchAdminHospitals, updateAdminHospitalStatus } from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import { HospitalFormModal } from '../../components/admin/HospitalFormModal';
import { SpecialtyManagerPanel } from '../../components/admin/SpecialtyManagerPanel';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { ActiveStatusBadge, DataOriginBadge } from '../../components/common/StatusBadge';
import type { HospitalDetail } from '../../types/admin';
import type { DataOrigin } from '../../types/auth';

interface HospitalsManagementPageProps {
  initialTab?: 'hospitals' | 'specialties';
}

export function HospitalsManagementPage({
  initialTab = 'hospitals',
}: HospitalsManagementPageProps) {
  const [activeTab, setActiveTab] = useState<'hospitals' | 'specialties'>(initialTab);

  const [hospitals, setHospitals] = useState<HospitalDetail[]>([]);
  const [loading, setLoading] = useState(initialTab === 'hospitals');
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  const [searchQuery, setSearchQuery] = useState('');
  const [cityFilter, setCityFilter] = useState('');
  const [regionFilter, setRegionFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');
  const [originFilter, setOriginFilter] = useState<'all' | DataOrigin>('all');

  const [modalOpen, setModalOpen] = useState(false);
  const [editingHospital, setEditingHospital] = useState<HospitalDetail | null>(null);
  const [statusTarget, setStatusTarget] = useState<HospitalDetail | null>(null);
  const [statusLoading, setStatusLoading] = useState(false);

  const mountedRef = useRef(false);
  const requestSeqRef = useRef(0);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

  const loadHospitals = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAdminHospitals({
        q: searchQuery.trim() || undefined,
        city: cityFilter.trim() || undefined,
        region: regionFilter.trim() || undefined,
        is_active: statusFilter === 'all' ? undefined : statusFilter === 'active',
        data_origin: originFilter === 'all' ? undefined : originFilter,
      });
      if (seq === requestSeqRef.current) {
        setHospitals(data);
      }
    } catch (err) {
      if (seq === requestSeqRef.current) {
        setError(extractApiErrorMessage(err, 'Unable to load registered hospitals.'));
      }
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, [searchQuery, cityFilter, regionFilter, statusFilter, originFilter]);

  useEffect(() => {
    if (activeTab !== 'hospitals') {
      return;
    }
    if (!mountedRef.current) {
      mountedRef.current = true;
      void loadHospitals();
      return;
    }
    const timer = window.setTimeout(() => {
      void loadHospitals();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [activeTab, loadHospitals]);

  const handleSaved = (saved: HospitalDetail, mode: 'create' | 'edit') => {
    setFeedback({
      variant: 'success',
      message:
        mode === 'create'
          ? `Hospital "${saved.name}" (${saved.code}) registered successfully.`
          : `Hospital "${saved.name}" details updated.`,
    });
    void loadHospitals();
  };

  const handleConfirmStatusChange = async () => {
    if (!statusTarget) {
      return;
    }
    const nextActive = !statusTarget.is_active;
    setStatusLoading(true);
    try {
      const updated = await updateAdminHospitalStatus(statusTarget.id, nextActive);
      setFeedback({
        variant: 'success',
        message: `Hospital "${updated.name}" is now ${updated.is_active ? 'active' : 'inactive'}.`,
      });
      setStatusTarget(null);
      await loadHospitals();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update hospital status.'),
      });
      setStatusTarget(null);
    } finally {
      setStatusLoading(false);
    }
  };

  const resetFilters = () => {
    setSearchQuery('');
    setCityFilter('');
    setRegionFilter('');
    setStatusFilter('all');
    setOriginFilter('all');
  };

  const hasFilters = Boolean(
    searchQuery || cityFilter || regionFilter || statusFilter !== 'all' || originFilter !== 'all'
  );

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2.5 py-0.5 text-xs font-medium text-clinical-800">
              <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
              Network Directory &amp; Taxonomy
            </div>
            <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-900">
              Hospital &amp; Specialty Management
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Register partner hospitals, inspect operational units, and govern the canonical specialty catalog.
            </p>
          </div>
          {activeTab === 'hospitals' && (
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                onClick={() => void loadHospitals()}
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
                onClick={() => {
                  setEditingHospital(null);
                  setModalOpen(true);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-clinical-800"
              >
                <Plus className="h-4 w-4" aria-hidden="true" />
                Register Hospital
              </button>
            </div>
          )}
        </div>

        <div className="mt-6 flex gap-2 border-t border-slate-100 pt-4" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'hospitals'}
            onClick={() => setActiveTab('hospitals')}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
              activeTab === 'hospitals'
                ? 'bg-clinical-700 text-white shadow-sm'
                : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
            }`}
          >
            <Building2 className="h-4 w-4" aria-hidden="true" />
            Registered Hospitals
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'specialties'}
            onClick={() => setActiveTab('specialties')}
            className={`inline-flex items-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium transition-colors ${
              activeTab === 'specialties'
                ? 'bg-clinical-700 text-white shadow-sm'
                : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
            }`}
          >
            <Stethoscope className="h-4 w-4" aria-hidden="true" />
            Specialty Catalog
          </button>
        </div>
      </section>

      {activeTab === 'specialties' ? (
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <SpecialtyManagerPanel />
        </section>
      ) : (
        <div className="space-y-5">
          {feedback && (
            <FeedbackBanner
              variant={feedback.variant}
              message={feedback.message}
              onDismiss={() => setFeedback(null)}
            />
          )}

          <section
            aria-label="Filter hospitals"
            className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:grid-cols-2 lg:grid-cols-6"
          >
            <div className="lg:col-span-2">
              <label htmlFor="hospital-search" className="block text-xs font-medium text-slate-600">
                Search Name or Code
              </label>
              <div className="relative mt-1">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  id="hospital-search"
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Hospital name, code..."
                  className="block w-full rounded-lg border border-slate-300 py-1.5 pl-9 pr-3 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                />
              </div>
            </div>

            <div>
              <label htmlFor="hospital-city-filter" className="block text-xs font-medium text-slate-600">
                City
              </label>
              <input
                id="hospital-city-filter"
                type="text"
                value={cityFilter}
                onChange={(e) => setCityFilter(e.target.value)}
                placeholder="e.g. Addis Ababa"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              />
            </div>

            <div>
              <label
                htmlFor="hospital-region-filter"
                className="block text-xs font-medium text-slate-600"
              >
                Region
              </label>
              <input
                id="hospital-region-filter"
                type="text"
                value={regionFilter}
                onChange={(e) => setRegionFilter(e.target.value)}
                placeholder="e.g. Amhara"
                className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              />
            </div>

            <div>
              <label
                htmlFor="hospital-status-filter"
                className="block text-xs font-medium text-slate-600"
              >
                Status
              </label>
              <select
                id="hospital-status-filter"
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
                htmlFor="hospital-origin-filter"
                className="block text-xs font-medium text-slate-600"
              >
                Data Origin
              </label>
              <div className="mt-1 flex gap-2">
                <select
                  id="hospital-origin-filter"
                  value={originFilter}
                  onChange={(e) => setOriginFilter(e.target.value as 'all' | DataOrigin)}
                  className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                >
                  <option value="all">All Origins</option>
                  <option value="DEMO_SEED">Demo Seed</option>
                  <option value="ADMIN_REGISTERED">Admin Registered</option>
                  <option value="VERIFIED_OPERATIONAL">Verified Operational</option>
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
          </section>

          {loading && (
            <div
              role="status"
              className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
            >
              <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
              <span>Loading registered hospitals...</span>
            </div>
          )}

          {!loading && error && <FeedbackBanner variant="error" message={error} />}

          {!loading && !error && hospitals.length === 0 && (
            <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center shadow-sm">
              <Building2 className="mx-auto h-9 w-9 text-slate-400" aria-hidden="true" />
              <p className="mt-3 text-sm font-semibold text-slate-900">
                No registered hospitals found
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {hasFilters
                  ? 'Try adjusting or clearing your search filters.'
                  : 'Register a hospital facility to begin configuring departments and liaisons.'}
              </p>
            </div>
          )}

          {!loading && !error && hospitals.length > 0 && (
            <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
              <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
                <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Hospital &amp; Code</th>
                    <th className="px-4 py-3">Location</th>
                    <th className="px-4 py-3">Facility Level</th>
                    <th className="px-4 py-3">Origin</th>
                    <th className="px-4 py-3">Departments</th>
                    <th className="px-4 py-3">Liaisons</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {hospitals.map((hospital) => (
                    <tr key={hospital.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3.5">
                        <Link
                          to={`/admin/hospitals/${hospital.id}`}
                          className="font-semibold text-slate-900 hover:text-clinical-700 hover:underline"
                        >
                          {hospital.name}
                        </Link>
                        <p className="mt-0.5 font-mono text-xs text-slate-500">{hospital.code}</p>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-slate-700">
                        <p className="font-medium text-slate-800">{hospital.city}</p>
                        <p className="text-slate-500">
                          {hospital.region ? `${hospital.region}, ` : ''}
                          {hospital.country}
                        </p>
                      </td>
                      <td className="px-4 py-3.5 text-xs text-slate-600">
                        {hospital.facility_level ?? '—'}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5">
                        <DataOriginBadge origin={hospital.data_origin} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5 text-xs font-semibold text-slate-700">
                        {hospital.department_count}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5 text-xs font-semibold text-slate-700">
                        {hospital.active_liaison_count}
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5">
                        <ActiveStatusBadge isActive={hospital.is_active} />
                      </td>
                      <td className="whitespace-nowrap px-4 py-3.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            to={`/admin/hospitals/${hospital.id}`}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                            Details
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingHospital(hospital);
                              setModalOpen(true);
                            }}
                            className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                          >
                            <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                            Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setStatusTarget(hospital)}
                            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                              hospital.is_active
                                ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                                : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                            }`}
                          >
                            <Power className="h-3.5 w-3.5" aria-hidden="true" />
                            {hospital.is_active ? 'Deactivate' : 'Activate'}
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
      )}

      <HospitalFormModal
        isOpen={modalOpen}
        hospital={editingHospital}
        onClose={() => setModalOpen(false)}
        onSaved={handleSaved}
      />

      <ConfirmDialog
        isOpen={Boolean(statusTarget)}
        title={
          statusTarget?.is_active
            ? `Deactivate "${statusTarget.name}"?`
            : `Activate "${statusTarget?.name}"?`
        }
        description={
          statusTarget?.is_active
            ? 'Deactivating a hospital revokes active liaison hospital access and prevents new active liaison assignments until reactivated. Historical records remain preserved.'
            : 'Reactivating this hospital restores it to the active network directory.'
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate Hospital' : 'Activate Hospital'}
        variant={statusTarget?.is_active ? 'danger' : 'primary'}
        loading={statusLoading}
        onConfirm={() => void handleConfirmStatusChange()}
        onCancel={() => setStatusTarget(null)}
      />
    </div>
  );
}
