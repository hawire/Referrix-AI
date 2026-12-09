import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  createLiaisonAssignment,
  fetchHospitalDepartments,
  updateLiaisonAssignment,
} from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  CreateLiaisonAssignmentPayload,
  HospitalDepartmentDetail,
  HospitalDetail,
  UpdateLiaisonAssignmentPayload,
} from '../../types/admin';
import type { LiaisonAssignment, LiaisonRole, UserRole } from '../../types/auth';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';

interface AssignmentFormModalProps {
  isOpen: boolean;
  userId: string;
  userRole: UserRole;
  assignment?: LiaisonAssignment | null;
  hospitals: HospitalDetail[];
  onClose: () => void;
  onSaved: (assignment: LiaisonAssignment, mode: 'create' | 'edit') => void;
}

export function AssignmentFormModal({
  isOpen,
  userId,
  userRole,
  assignment,
  hospitals,
  onClose,
  onSaved,
}: AssignmentFormModalProps) {
  const isEdit = Boolean(assignment);

  const [hospitalId, setHospitalId] = useState('');
  const [departmentId, setDepartmentId] = useState('');
  const [liaisonRole, setLiaisonRole] = useState<LiaisonRole>('REFERRING');
  const [isPrimary, setIsPrimary] = useState(false);
  const [isActive, setIsActive] = useState(true);

  const [departmentsByHospital, setDepartmentsByHospital] = useState<
    Record<string, HospitalDepartmentDetail[]>
  >({});
  const [loadingDepartments, setLoadingDepartments] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setError(null);
    if (assignment) {
      setHospitalId(assignment.hospital_id);
      setDepartmentId(assignment.department_id ?? '');
      setLiaisonRole(assignment.liaison_role);
      setIsPrimary(assignment.is_primary);
      setIsActive(assignment.is_active);
    } else {
      setHospitalId('');
      setDepartmentId('');
      setLiaisonRole(userRole === 'RECEIVING_LIAISON' ? 'RECEIVING' : 'REFERRING');
      setIsPrimary(false);
      setIsActive(true);
    }
  }, [isOpen, assignment, userRole]);

  useEffect(() => {
    if (!isOpen || !hospitalId) {
      return;
    }
    if (departmentsByHospital[hospitalId]) {
      return;
    }

    let cancelled = false;
    setLoadingDepartments(true);
    fetchHospitalDepartments(hospitalId)
      .then((list) => {
        if (!cancelled) {
          setDepartmentsByHospital((prev) => ({ ...prev, [hospitalId]: list }));
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(extractApiErrorMessage(err, 'Unable to load departments for selected hospital.'));
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoadingDepartments(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen, hospitalId, departmentsByHospital]);

  const selectableHospitals = useMemo(() => {
    const active = hospitals.filter((h) => h.is_active);
    if (
      isEdit &&
      assignment?.hospital &&
      !assignment.hospital.is_active &&
      !active.some((h) => h.id === assignment.hospital_id)
    ) {
      return [
        ...active,
        {
          ...assignment.hospital,
          country: 'Ethiopia',
          address: null,
          contact_phone: null,
          contact_email: null,
          notes: null,
          created_at: '',
          updated_at: '',
          department_count: 0,
          active_liaison_count: 0,
        },
      ];
    }
    return active;
  }, [hospitals, isEdit, assignment]);

  const hospitalDepartments = departmentsByHospital[hospitalId] ?? [];
  const activeDepartments = hospitalDepartments.filter((d) => d.is_active);

  const selectedHospitalObj = selectableHospitals.find((h) => h.id === hospitalId);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    if (!hospitalId) {
      setError('Please select a hospital.');
      return;
    }

    if (isActive && selectedHospitalObj && !selectedHospitalObj.is_active) {
      setError('Inactive hospitals cannot receive new or updated active assignments.');
      return;
    }

    if (isActive && departmentId) {
      const selectedDept = hospitalDepartments.find((d) => d.id === departmentId);
      if (selectedDept && !selectedDept.is_active) {
        setError('Inactive departments cannot receive active liaison assignments.');
        return;
      }
    }

    if (!isActive && isPrimary) {
      setError('An inactive assignment cannot be designated as primary.');
      return;
    }

    setSubmitting(true);
    try {
      if (isEdit && assignment) {
        const payload: UpdateLiaisonAssignmentPayload = {
          hospital_id: hospitalId,
          department_id: departmentId || null,
          liaison_role: liaisonRole,
          is_primary: isActive ? isPrimary : false,
          is_active: isActive,
        };
        const updated = await updateLiaisonAssignment(assignment.id, payload);
        onSaved(updated, 'edit');
      } else {
        const payload: CreateLiaisonAssignmentPayload = {
          hospital_id: hospitalId,
          department_id: departmentId || null,
          liaison_role: liaisonRole,
          is_primary: isPrimary,
        };
        const created = await createLiaisonAssignment(userId, payload);
        onSaved(created, 'create');
      }
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to save liaison assignment.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? 'Edit Hospital Assignment' : 'Assign Liaison to Hospital'}
      subtitle="Configure hospital scope, optional clinical department, responsibility, and primary status."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div>
          <label htmlFor="assign-hospital" className="block text-sm font-medium text-slate-700">
            Hospital *
          </label>
          <select
            id="assign-hospital"
            required
            value={hospitalId}
            onChange={(e) => {
              setHospitalId(e.target.value);
              setDepartmentId('');
            }}
            className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          >
            <option value="">Select an active hospital...</option>
            {selectableHospitals.map((h) => (
              <option key={h.id} value={h.id} disabled={isActive && !h.is_active}>
                {h.name} ({h.code}){!h.is_active ? ' — Inactive' : ''}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="assign-department" className="block text-sm font-medium text-slate-700">
              Department (Within Selected Hospital)
            </label>
            <select
              id="assign-department"
              value={departmentId}
              disabled={!hospitalId || loadingDepartments}
              onChange={(e) => setDepartmentId(e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20 disabled:bg-slate-100 disabled:text-slate-500"
            >
              <option value="">
                {loadingDepartments ? 'Loading departments...' : 'Hospital-wide (no department)'}
              </option>
              {activeDepartments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                  {d.code ? ` (${d.code})` : ''}
                </option>
              ))}
              {isEdit &&
                assignment?.department &&
                assignment.hospital_id === hospitalId &&
                !assignment.department.is_active && (
                  <option value={assignment.department.id} disabled={isActive}>
                    {assignment.department.name} — Inactive
                  </option>
                )}
            </select>
          </div>

          <div>
            <label htmlFor="assign-role" className="block text-sm font-medium text-slate-700">
              Responsibility *
            </label>
            <select
              id="assign-role"
              value={liaisonRole}
              onChange={(e) => setLiaisonRole(e.target.value as LiaisonRole)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="REFERRING">Referring</option>
              <option value="RECEIVING">Receiving</option>
            </select>
          </div>
        </div>

        {isEdit && (
          <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => {
                const nextActive = e.target.checked;
                setIsActive(nextActive);
                if (!nextActive) {
                  setIsPrimary(false);
                }
              }}
              className="h-4 w-4 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600"
            />
            <span>Assignment is active</span>
          </label>
        )}

        <label
          className={`flex items-center gap-2 rounded-lg border px-3 py-2.5 text-sm ${
            !isActive
              ? 'border-slate-200 bg-slate-100 text-slate-400'
              : 'border-slate-200 bg-slate-50 text-slate-700'
          }`}
        >
          <input
            type="checkbox"
            checked={isPrimary}
            disabled={!isActive}
            onChange={(e) => setIsPrimary(e.target.checked)}
            className="h-4 w-4 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600 disabled:opacity-50"
          />
          <span>
            Set as primary hospital assignment
            {!isActive && ' (activate assignment first)'}
          </span>
        </label>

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
            {submitting ? 'Saving...' : isEdit ? 'Save Assignment' : 'Create Assignment'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
