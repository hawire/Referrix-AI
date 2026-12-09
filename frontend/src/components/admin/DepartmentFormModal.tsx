import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { createHospitalDepartment, updateHospitalDepartment } from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  DepartmentCreatePayload,
  DepartmentUpdatePayload,
  HospitalDepartmentDetail,
  SpecialtyDetail,
} from '../../types/admin';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';

const CODE_REGEX = /^[A-Z0-9][A-Z0-9_-]*$/;

interface DepartmentFormModalProps {
  isOpen: boolean;
  hospitalId: string;
  department?: HospitalDepartmentDetail | null;
  specialties: SpecialtyDetail[];
  onClose: () => void;
  onSaved: (department: HospitalDepartmentDetail, mode: 'create' | 'edit') => void;
}

export function DepartmentFormModal({
  isOpen,
  hospitalId,
  department,
  specialties,
  onClose,
  onSaved,
}: DepartmentFormModalProps) {
  const isEdit = Boolean(department);

  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [specialtyId, setSpecialtyId] = useState('');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setError(null);
    if (department) {
      setName(department.name);
      setCode(department.code ?? '');
      setSpecialtyId(department.specialty_id ?? '');
      setDescription(department.description ?? '');
    } else {
      setName('');
      setCode('');
      setSpecialtyId('');
      setDescription('');
    }
  }, [isOpen, department]);

  const selectableSpecialties = useMemo(() => {
    const active = specialties.filter((s) => s.is_active);
    if (
      isEdit &&
      department?.specialty &&
      !department.specialty.is_active &&
      !active.some((s) => s.id === department.specialty?.id)
    ) {
      return [
        ...active,
        {
          ...department.specialty,
          description: null,
          created_at: '',
          updated_at: '',
          department_count: 0,
        },
      ];
    }
    return active;
  }, [specialties, isEdit, department]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const trimmedName = name.trim();
    const normalizedCode = code.trim().toUpperCase();

    if (trimmedName.length < 2) {
      setError('Department name must be at least 2 characters.');
      return;
    }
    if (normalizedCode) {
      if (normalizedCode.length < 2 || normalizedCode.length > 64 || !CODE_REGEX.test(normalizedCode)) {
        setError(
          "Department code must be 2–64 characters, start with A-Z or 0-9, and contain only A-Z, 0-9, '-' or '_'."
        );
        return;
      }
    }

    if (specialtyId) {
      const selected = selectableSpecialties.find((s) => s.id === specialtyId);
      const isUnchangedExisting = isEdit && department?.specialty_id === specialtyId;
      if (!selected || (!selected.is_active && !isUnchangedExisting)) {
        setError('Departments can only be associated with an active canonical specialty.');
        return;
      }
    }

    setSubmitting(true);
    try {
      if (isEdit && department) {
        const payload: DepartmentUpdatePayload = {
          name: trimmedName,
          code: normalizedCode || null,
          specialty_id: specialtyId || null,
          description: description.trim() || null,
        };
        const updated = await updateHospitalDepartment(hospitalId, department.id, payload);
        onSaved(updated, 'edit');
      } else {
        const payload: DepartmentCreatePayload = {
          name: trimmedName,
          code: normalizedCode || null,
          specialty_id: specialtyId || null,
          description: description.trim() || null,
        };
        const created = await createHospitalDepartment(hospitalId, payload);
        onSaved(created, 'create');
      }
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to save department.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Department: ${department?.name}` : 'Add Hospital Department'}
      subtitle="Departments organize operational units and optionally map to a canonical specialty."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div>
          <label htmlFor="dept-name" className="block text-sm font-medium text-slate-700">
            Department Name *
          </label>
          <input
            id="dept-name"
            type="text"
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Cardiology & Coronary Care"
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="dept-code" className="block text-sm font-medium text-slate-700">
              Department Code
            </label>
            <input
              id="dept-code"
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="e.g. CARD-CCU"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="dept-specialty" className="block text-sm font-medium text-slate-700">
              Canonical Specialty
            </label>
            <select
              id="dept-specialty"
              value={specialtyId}
              onChange={(e) => setSpecialtyId(e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="">No specialty linked</option>
              {selectableSpecialties.map((spec) => (
                <option key={spec.id} value={spec.id}>
                  {spec.name} ({spec.code})
                  {!spec.is_active ? ' — Inactive (existing link)' : ''}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label htmlFor="dept-description" className="block text-sm font-medium text-slate-700">
            Description
          </label>
          <textarea
            id="dept-description"
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Clinical scope, intake unit notes..."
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
            {submitting ? 'Saving...' : isEdit ? 'Save Department' : 'Create Department'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
