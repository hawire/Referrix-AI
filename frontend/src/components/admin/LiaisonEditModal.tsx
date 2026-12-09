import { useEffect, useState, type FormEvent } from 'react';
import { updateAdminLiaisonUser } from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type { EditableLiaisonRole, UpdateLiaisonUserPayload } from '../../types/admin';
import type { UserProfile } from '../../types/auth';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';

interface LiaisonEditModalProps {
  isOpen: boolean;
  liaison: UserProfile | null;
  onClose: () => void;
  onSaved: (updated: UserProfile) => void;
}

export function LiaisonEditModal({ isOpen, liaison, onClose, onSaved }: LiaisonEditModalProps) {
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [role, setRole] = useState<EditableLiaisonRole>('REFERRING_LIAISON');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !liaison) {
      return;
    }
    setError(null);
    setFullName(liaison.full_name);
    setEmail(liaison.email);
    setPhone(liaison.phone ?? '');
    setRole(
      liaison.role === 'RECEIVING_LIAISON' ? 'RECEIVING_LIAISON' : 'REFERRING_LIAISON'
    );
  }, [isOpen, liaison]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!liaison) {
      return;
    }
    setError(null);

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim().toLowerCase();

    if (trimmedName.length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError('Please enter a valid email address.');
      return;
    }

    const payload: UpdateLiaisonUserPayload = {
      full_name: trimmedName,
      email: trimmedEmail,
      phone: phone.trim() || null,
      role,
    };

    setSubmitting(true);
    try {
      const updated = await updateAdminLiaisonUser(liaison.id, payload);
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to update liaison profile.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title={liaison ? `Edit Liaison: ${liaison.full_name}` : 'Edit Liaison Profile'}
      subtitle="Update liaison contact metadata and clinical referral role."
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div>
          <label htmlFor="edit-liaison-name" className="block text-sm font-medium text-slate-700">
            Full Name *
          </label>
          <input
            id="edit-liaison-name"
            type="text"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div>
          <label htmlFor="edit-liaison-email" className="block text-sm font-medium text-slate-700">
            Email Address *
          </label>
          <input
            id="edit-liaison-email"
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="edit-liaison-phone" className="block text-sm font-medium text-slate-700">
              Phone Number
            </label>
            <input
              id="edit-liaison-phone"
              type="text"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="Optional"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="edit-liaison-role" className="block text-sm font-medium text-slate-700">
              Liaison Role *
            </label>
            <select
              id="edit-liaison-role"
              value={role}
              onChange={(e) => setRole(e.target.value as EditableLiaisonRole)}
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            >
              <option value="REFERRING_LIAISON">Referring Liaison</option>
              <option value="RECEIVING_LIAISON">Receiving Liaison</option>
            </select>
          </div>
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
            {submitting ? 'Saving...' : 'Save Liaison Changes'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
