import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Edit3, Plus, Power, RefreshCw, Search, Stethoscope } from 'lucide-react';
import {
  createAdminSpecialty,
  fetchAdminSpecialties,
  updateAdminSpecialty,
  updateAdminSpecialtyStatus,
} from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  SpecialtyCreatePayload,
  SpecialtyDetail,
  SpecialtyUpdatePayload,
} from '../../types/admin';
import { ConfirmDialog } from '../common/ConfirmDialog';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';
import { ActiveStatusBadge } from '../common/StatusBadge';

const CODE_REGEX = /^[A-Z0-9][A-Z0-9_-]*$/;

interface SpecialtyFormModalProps {
  isOpen: boolean;
  specialty?: SpecialtyDetail | null;
  onClose: () => void;
  onSaved: (specialty: SpecialtyDetail, mode: 'create' | 'edit') => void;
}

function SpecialtyFormModal({ isOpen, specialty, onClose, onSaved }: SpecialtyFormModalProps) {
  const isEdit = Boolean(specialty);

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [category, setCategory] = useState('');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setError(null);
    if (specialty) {
      setCode(specialty.code);
      setName(specialty.name);
      setCategory(specialty.category ?? '');
      setDescription(specialty.description ?? '');
    } else {
      setCode('');
      setName('');
      setCategory('');
      setDescription('');
    }
  }, [isOpen, specialty]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const normalizedCode = code.trim().toUpperCase();
    const trimmedName = name.trim();

    if (normalizedCode.length < 2 || normalizedCode.length > 64 || !CODE_REGEX.test(normalizedCode)) {
      setError(
        "Specialty code must be 2–64 characters, start with A-Z or 0-9, and contain only A-Z, 0-9, '-' or '_'."
      );
      return;
    }
    if (trimmedName.length < 2) {
      setError('Specialty name must be at least 2 characters.');
      return;
    }

    setSubmitting(true);
    try {
      if (isEdit && specialty) {
        const payload: SpecialtyUpdatePayload = {
          code: normalizedCode,
          name: trimmedName,
          category: category.trim() || null,
          description: description.trim() || null,
        };
        const updated = await updateAdminSpecialty(specialty.id, payload);
        onSaved(updated, 'edit');
      } else {
        const payload: SpecialtyCreatePayload = {
          code: normalizedCode,
          name: trimmedName,
          category: category.trim() || null,
          description: description.trim() || null,
        };
        const created = await createAdminSpecialty(payload);
        onSaved(created, 'create');
      }
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to save specialty.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Specialty: ${specialty?.name}` : 'Create Canonical Specialty'}
      subtitle="Canonical specialties standardize department taxonomy across all hospitals."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="spec-code" className="block text-sm font-medium text-slate-700">
              Specialty Code *
            </label>
            <input
              id="spec-code"
              type="text"
              required
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="e.g. CARD"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="spec-category" className="block text-sm font-medium text-slate-700">
              Category
            </label>
            <input
              id="spec-category"
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="e.g. Medical, Surgical"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>
        </div>

        <div>
          <label htmlFor="spec-name" className="block text-sm font-medium text-slate-700">
            Specialty Name *
          </label>
          <input
            id="spec-name"
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Cardiology"
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div>
          <label htmlFor="spec-description" className="block text-sm font-medium text-slate-700">
            Description
          </label>
          <textarea
            id="spec-description"
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Clinical definition or referral guidance..."
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div className="flex justify-end gap-2.5 border-t border-slate-100 pt-4">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-clinical-700 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-clinical-800 disabled:opacity-60"
          >
            {submitting ? 'Saving...' : isEdit ? 'Save Specialty' : 'Create Specialty'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}

interface SpecialtyManagerPanelProps {
  onSpecialtiesChanged?: () => void;
}

export function SpecialtyManagerPanel({ onSpecialtiesChanged }: SpecialtyManagerPanelProps) {
  const [specialties, setSpecialties] = useState<SpecialtyDetail[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(
    null
  );

  const [searchQuery, setSearchQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all');

  const [modalOpen, setModalOpen] = useState(false);
  const [editingSpecialty, setEditingSpecialty] = useState<SpecialtyDetail | null>(null);
  const [statusTarget, setStatusTarget] = useState<SpecialtyDetail | null>(null);
  const [statusLoading, setStatusLoading] = useState(false);

  const mountedRef = useRef(false);
  const requestSeqRef = useRef(0);

  const loadSpecialties = useCallback(
    async (overrides?: { q?: string; category?: string; status?: 'all' | 'active' | 'inactive' }) => {
      const qVal = overrides?.q ?? searchQuery;
      const catVal = overrides?.category ?? categoryFilter;
      const statVal = overrides?.status ?? statusFilter;
      const seq = ++requestSeqRef.current;

      setLoading(true);
      setError(null);
      try {
        const data = await fetchAdminSpecialties({
          q: qVal.trim() || undefined,
          category: catVal.trim() || undefined,
          is_active: statVal === 'all' ? undefined : statVal === 'active',
        });
        if (seq === requestSeqRef.current) {
          setSpecialties(data);
        }
      } catch (err) {
        if (seq === requestSeqRef.current) {
          setError(extractApiErrorMessage(err, 'Unable to load specialties catalog.'));
        }
      } finally {
        if (seq === requestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [searchQuery, categoryFilter, statusFilter]
  );

  useEffect(() => {
    if (!mountedRef.current) {
      mountedRef.current = true;
      void loadSpecialties();
      return;
    }
    const timer = window.setTimeout(() => {
      void loadSpecialties();
    }, 150);
    return () => window.clearTimeout(timer);
  }, [loadSpecialties]);

  const handleSaved = (saved: SpecialtyDetail, mode: 'create' | 'edit') => {
    setFeedback({
      variant: 'success',
      message:
        mode === 'create'
          ? `Specialty "${saved.name}" (${saved.code}) created.`
          : `Specialty "${saved.name}" updated.`,
    });
    void loadSpecialties();
    onSpecialtiesChanged?.();
  };

  const handleConfirmStatusChange = async () => {
    if (!statusTarget) {
      return;
    }
    const nextActive = !statusTarget.is_active;
    setStatusLoading(true);
    try {
      const updated = await updateAdminSpecialtyStatus(statusTarget.id, nextActive);
      setFeedback({
        variant: 'success',
        message: `Specialty "${updated.name}" ${updated.is_active ? 'activated' : 'deactivated'}.`,
      });
      setStatusTarget(null);
      await loadSpecialties();
      onSpecialtiesChanged?.();
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update specialty status.'),
      });
      setStatusTarget(null);
    } finally {
      setStatusLoading(false);
    }
  };

  const resetFilters = () => {
    setSearchQuery('');
    setCategoryFilter('');
    setStatusFilter('all');
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Canonical Specialty Catalog</h2>
          <p className="text-xs text-slate-500">
            Manage standardized medical specialties linked across hospital departments.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void loadSpecialties()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
          <button
            type="button"
            onClick={() => {
              setEditingSpecialty(null);
              setModalOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add Specialty
          </button>
        </div>
      </div>

      {feedback && (
        <FeedbackBanner
          variant={feedback.variant}
          message={feedback.message}
          onDismiss={() => setFeedback(null)}
        />
      )}

      <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-4">
        <div className="sm:col-span-2">
          <label htmlFor="specialty-search" className="block text-xs font-medium text-slate-600">
            Search Specialties
          </label>
          <div className="relative mt-1">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
            <input
              id="specialty-search"
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Name, code, or description..."
              className="block w-full rounded-lg border border-slate-300 bg-white py-1.5 pl-9 pr-3 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>
        </div>

        <div>
          <label htmlFor="specialty-category-filter" className="block text-xs font-medium text-slate-600">
            Category
          </label>
          <input
            id="specialty-category-filter"
            type="text"
            value={categoryFilter}
            onChange={(e) => setCategoryFilter(e.target.value)}
            placeholder="e.g. Surgical"
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div>
          <label htmlFor="specialty-status-filter" className="block text-xs font-medium text-slate-600">
            Status
          </label>
          <div className="mt-1 flex gap-2">
            <select
              id="specialty-status-filter"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')}
              className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="all">All Statuses</option>
              <option value="active">Active Only</option>
              <option value="inactive">Inactive Only</option>
            </select>
            {(searchQuery || categoryFilter || statusFilter !== 'all') && (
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

      {loading && (
        <div role="status" className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600">
          <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
          <span>Loading specialties...</span>
        </div>
      )}

      {!loading && error && <FeedbackBanner variant="error" message={error} />}

      {!loading && !error && specialties.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
          <Stethoscope className="mx-auto h-8 w-8 text-slate-400" aria-hidden="true" />
          <p className="mt-2 text-sm font-medium text-slate-900">No specialties match your filters</p>
          <p className="mt-1 text-xs text-slate-500">
            Register canonical medical specialties so hospitals can map operational departments.
          </p>
        </div>
      )}

      {!loading && !error && specialties.length > 0 && (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Specialty</th>
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">Linked Departments</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {specialties.map((item) => (
                <tr key={item.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <p className="font-medium text-slate-900">{item.name}</p>
                    {item.description && (
                      <p className="mt-0.5 line-clamp-1 text-xs text-slate-500">{item.description}</p>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 font-mono text-xs font-semibold text-slate-700">
                    {item.code}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                    {item.category ?? '—'}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-xs font-medium text-slate-700">
                    {item.department_count}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3">
                    <ActiveStatusBadge isActive={item.is_active} />
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingSpecialty(item);
                          setModalOpen(true);
                        }}
                        className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Edit3 className="h-3.5 w-3.5" aria-hidden="true" />
                        Edit
                      </button>
                      <button
                        type="button"
                        onClick={() => setStatusTarget(item)}
                        className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium ${
                          item.is_active
                            ? 'border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100'
                            : 'border border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                        }`}
                      >
                        <Power className="h-3.5 w-3.5" aria-hidden="true" />
                        {item.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <SpecialtyFormModal
        isOpen={modalOpen}
        specialty={editingSpecialty}
        onClose={() => setModalOpen(false)}
        onSaved={handleSaved}
      />

      <ConfirmDialog
        isOpen={Boolean(statusTarget)}
        title={
          statusTarget?.is_active
            ? `Deactivate Specialty "${statusTarget.name}"?`
            : `Activate Specialty "${statusTarget?.name}"?`
        }
        description={
          statusTarget?.is_active
            ? 'Existing hospital departments linked to this specialty will preserve their historical association, but new departments cannot link to it while inactive.'
            : 'Reactivating this specialty will allow hospital departments to select it again.'
        }
        confirmLabel={statusTarget?.is_active ? 'Deactivate Specialty' : 'Activate Specialty'}
        variant={statusTarget?.is_active ? 'danger' : 'primary'}
        loading={statusLoading}
        onConfirm={() => void handleConfirmStatusChange()}
        onCancel={() => setStatusTarget(null)}
      />
    </div>
  );
}
