import { useEffect, useState, type FormEvent } from 'react';
import { Eye, EyeOff } from 'lucide-react';
import { createAdminLiaisonUser, fetchHospitalDepartments } from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  CreateLiaisonUserPayload,
  EditableLiaisonRole,
  HospitalDepartmentDetail,
  HospitalDetail,
} from '../../types/admin';
import type { UserProfile } from '../../types/auth';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';

interface LiaisonCreateModalProps {
  isOpen: boolean;
  hospitals: HospitalDetail[];
  onClose: () => void;
  onCreated: (user: UserProfile) => void;
}

export function LiaisonCreateModal({
  isOpen,
  hospitals,
  onClose,
  onCreated,
}: LiaisonCreateModalProps) {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [role, setRole] = useState<EditableLiaisonRole>('REFERRING_LIAISON');
  const [phone, setPhone] = useState('');
  const [hospitalId, setHospitalId] = useState('');
  const [departmentId, setDepartmentId] = useState('');
  const [createPrimaryAssignment, setCreatePrimaryAssignment] = useState(true);

  const [departmentsByHospital, setDepartmentsByHospital] = useState<
    Record<string, HospitalDepartmentDetail[]>
  >({});
  const [loadingDepartments, setLoadingDepartments] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeHospitals = hospitals.filter((h) => h.is_active);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setFullName('');
    setEmail('');
    setPassword('');
    setShowPassword(false);
    setRole('REFERRING_LIAISON');
    setPhone('');
    setHospitalId('');
    setDepartmentId('');
    setCreatePrimaryAssignment(true);
    setError(null);
  }, [isOpen]);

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
          setError(extractApiErrorMessage(err, 'Unable to load hospital departments.'));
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

  const activeDepartments = (departmentsByHospital[hospitalId] ?? []).filter((d) => d.is_active);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim().toLowerCase();

    if (trimmedName.length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError('Please enter a valid institutional email address.');
      return;
    }
    if (password.length < 10) {
      setError('Initial password must be at least 10 characters.');
      return;
    }
    if (departmentId && !hospitalId) {
      setError('Select an active hospital before selecting a department.');
      return;
    }

    const payload: CreateLiaisonUserPayload = {
      full_name: trimmedName,
      email: trimmedEmail,
      password,
      role,
      phone: phone.trim() || null,
      primary_hospital_id: hospitalId || null,
      primary_department_id: hospitalId && departmentId ? departmentId : null,
      create_primary_assignment: hospitalId ? createPrimaryAssignment : false,
    };

    setSubmitting(true);
    try {
      const created = await createAdminLiaisonUser(payload);
      setPassword('');
      onCreated(created);
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to create liaison account.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title="Create Hospital Liaison Account"
      subtitle="Provision a Referring or Receiving Liaison account and optional primary hospital assignment."
      maxWidthClass="max-w-xl"
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <label htmlFor="liaison-full-name" className="block text-sm font-medium text-slate-700">
              Full Name *
            </label>
            <input
              id="liaison-full-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="e.g. Dr. Selamawit Bekele"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="liaison-email" className="block text-sm font-medium text-slate-700">
              Institutional Email *
            </label>
            <input
              id="liaison-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="selamawit@hospital.org"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="liaison-phone" className="block text-sm font-medium text-slate-700">
              Phone Number
            </label>
            <input
              id="liaison-phone"
              type="text"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+251911223344"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="liaison-role" className="block text-sm font-medium text-slate-700">
              Account Role *
            </label>
            <select
              id="liaison-role"
              value={role}
              onChange={(e) => setRole(e.target.value as EditableLiaisonRole)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="REFERRING_LIAISON">Referring Liaison</option>
              <option value="RECEIVING_LIAISON">Receiving Liaison</option>
            </select>
          </div>

          <div>
            <label htmlFor="liaison-password" className="block text-sm font-medium text-slate-700">
              Initial Password *
            </label>
            <div className="relative mt-1">
              <input
                id="liaison-password"
                type={showPassword ? 'text' : 'password'}
                required
                minLength={10}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Min. 10 characters"
                className="block w-full rounded-lg border border-slate-300 py-2 pl-3 pr-10 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide initial password' : 'Show initial password'}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slate-400 hover:text-slate-600"
              >
                {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
          </div>

          <div>
            <label htmlFor="liaison-hospital" className="block text-sm font-medium text-slate-700">
              Primary Hospital (Active Only)
            </label>
            <select
              id="liaison-hospital"
              value={hospitalId}
              onChange={(e) => {
                setHospitalId(e.target.value);
                setDepartmentId('');
              }}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="">Assign later</option>
              {activeHospitals.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="liaison-department" className="block text-sm font-medium text-slate-700">
              Primary Department
            </label>
            <select
              id="liaison-department"
              value={departmentId}
              disabled={!hospitalId || loadingDepartments}
              onChange={(e) => setDepartmentId(e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20 disabled:bg-slate-100 disabled:text-slate-500"
            >
              <option value="">
                {loadingDepartments ? 'Loading departments...' : 'Hospital-wide / No department'}
              </option>
              {activeDepartments.map((dept) => (
                <option key={dept.id} value={dept.id}>
                  {dept.name}
                  {dept.code ? ` (${dept.code})` : ''}
                </option>
              ))}
            </select>
          </div>
        </div>

        {hospitalId && (
          <label className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
            <input
              type="checkbox"
              checked={createPrimaryAssignment}
              onChange={(e) => setCreatePrimaryAssignment(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600"
            />
            <span>Create initial primary hospital liaison assignment automatically</span>
          </label>
        )}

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
            {submitting ? 'Creating...' : 'Create Liaison Account'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
