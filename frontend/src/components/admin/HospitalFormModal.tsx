import { useEffect, useState, type FormEvent } from 'react';
import { createAdminHospital, updateAdminHospital } from '../../api/admin';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  HospitalCreatePayload,
  HospitalDetail,
  HospitalUpdatePayload,
} from '../../types/admin';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ModalDialog } from '../common/ModalDialog';

const CODE_REGEX = /^[A-Z0-9][A-Z0-9_-]*$/;

interface HospitalFormModalProps {
  isOpen: boolean;
  hospital?: HospitalDetail | null;
  onClose: () => void;
  onSaved: (hospital: HospitalDetail, mode: 'create' | 'edit') => void;
}

export function HospitalFormModal({
  isOpen,
  hospital,
  onClose,
  onSaved,
}: HospitalFormModalProps) {
  const isEdit = Boolean(hospital);

  const [code, setCode] = useState('');
  const [name, setName] = useState('');
  const [city, setCity] = useState('');
  const [region, setRegion] = useState('');
  const [country, setCountry] = useState('Ethiopia');
  const [facilityLevel, setFacilityLevel] = useState('');
  const [address, setAddress] = useState('');
  const [contactPhone, setContactPhone] = useState('');
  const [contactEmail, setContactEmail] = useState('');
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setError(null);
    if (hospital) {
      setCode(hospital.code);
      setName(hospital.name);
      setCity(hospital.city);
      setRegion(hospital.region ?? '');
      setCountry(hospital.country);
      setFacilityLevel(hospital.facility_level ?? '');
      setAddress(hospital.address ?? '');
      setContactPhone(hospital.contact_phone ?? '');
      setContactEmail(hospital.contact_email ?? '');
      setNotes(hospital.notes ?? '');
    } else {
      setCode('');
      setName('');
      setCity('');
      setRegion('');
      setCountry('Ethiopia');
      setFacilityLevel('');
      setAddress('');
      setContactPhone('');
      setContactEmail('');
      setNotes('');
    }
  }, [isOpen, hospital]);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const normalizedCode = code.trim().toUpperCase();
    const trimmedName = name.trim();
    const trimmedCity = city.trim();
    const trimmedCountry = country.trim();
    const trimmedEmail = contactEmail.trim();

    if (normalizedCode.length < 2 || normalizedCode.length > 64 || !CODE_REGEX.test(normalizedCode)) {
      setError(
        "Hospital code must be 2–64 characters, start with A-Z or 0-9, and contain only A-Z, 0-9, '-' or '_'."
      );
      return;
    }
    if (trimmedName.length < 3) {
      setError('Hospital name must be at least 3 characters.');
      return;
    }
    if (trimmedCity.length < 2) {
      setError('City must be at least 2 characters.');
      return;
    }
    if (trimmedCountry.length < 2) {
      setError('Country must be at least 2 characters.');
      return;
    }
    if (trimmedEmail && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      setError('Please enter a valid contact email address or leave it blank.');
      return;
    }

    setSubmitting(true);
    try {
      if (isEdit && hospital) {
        const payload: HospitalUpdatePayload = {
          code: normalizedCode,
          name: trimmedName,
          city: trimmedCity,
          region: region.trim() || null,
          country: trimmedCountry,
          facility_level: facilityLevel.trim() || null,
          address: address.trim() || null,
          contact_phone: contactPhone.trim() || null,
          contact_email: trimmedEmail || null,
          notes: notes.trim() || null,
        };
        const updated = await updateAdminHospital(hospital.id, payload);
        onSaved(updated, 'edit');
      } else {
        const payload: HospitalCreatePayload = {
          code: normalizedCode,
          name: trimmedName,
          city: trimmedCity,
          region: region.trim() || null,
          country: trimmedCountry,
          facility_level: facilityLevel.trim() || null,
          address: address.trim() || null,
          contact_phone: contactPhone.trim() || null,
          contact_email: trimmedEmail || null,
          notes: notes.trim() || null,
        };
        const created = await createAdminHospital(payload);
        onSaved(created, 'create');
      }
      onClose();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to save hospital details.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ModalDialog
      isOpen={isOpen}
      onClose={onClose}
      title={isEdit ? `Edit Hospital: ${hospital?.name}` : 'Register Hospital Facility'}
      subtitle={
        isEdit
          ? 'Update hospital directory metadata while preserving historical referral records.'
          : 'Add a verified hospital facility to the Referrix AI referral network.'
      }
      maxWidthClass="max-w-2xl"
    >
      <form onSubmit={(e) => void handleSubmit(e)} noValidate className="space-y-4">
        {error && <FeedbackBanner variant="error" message={error} />}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="hospital-code" className="block text-sm font-medium text-slate-700">
              Hospital Code *
            </label>
            <input
              id="hospital-code"
              type="text"
              required
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
              placeholder="e.g. SPHMMC"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label
              htmlFor="hospital-facility-level"
              className="block text-sm font-medium text-slate-700"
            >
              Facility Level
            </label>
            <input
              id="hospital-facility-level"
              type="text"
              value={facilityLevel}
              onChange={(e) => setFacilityLevel(e.target.value)}
              placeholder="e.g. Comprehensive Specialized Hospital"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="hospital-name" className="block text-sm font-medium text-slate-700">
              Hospital Name *
            </label>
            <input
              id="hospital-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. St. Paul's Hospital Millennium Medical College"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-city" className="block text-sm font-medium text-slate-700">
              City *
            </label>
            <input
              id="hospital-city"
              type="text"
              required
              value={city}
              onChange={(e) => setCity(e.target.value)}
              placeholder="Addis Ababa"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-region" className="block text-sm font-medium text-slate-700">
              Region
            </label>
            <input
              id="hospital-region"
              type="text"
              value={region}
              onChange={(e) => setRegion(e.target.value)}
              placeholder="Addis Ababa / Amhara"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-country" className="block text-sm font-medium text-slate-700">
              Country *
            </label>
            <input
              id="hospital-country"
              type="text"
              required
              value={country}
              onChange={(e) => setCountry(e.target.value)}
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-address" className="block text-sm font-medium text-slate-700">
              Street / Sub-City Address
            </label>
            <input
              id="hospital-address"
              type="text"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              placeholder="Gulele Sub-City"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-phone" className="block text-sm font-medium text-slate-700">
              Contact Phone
            </label>
            <input
              id="hospital-phone"
              type="text"
              value={contactPhone}
              onChange={(e) => setContactPhone(e.target.value)}
              placeholder="+251112750125"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div>
            <label htmlFor="hospital-email" className="block text-sm font-medium text-slate-700">
              Contact Email
            </label>
            <input
              id="hospital-email"
              type="email"
              value={contactEmail}
              onChange={(e) => setContactEmail(e.target.value)}
              placeholder="liaison@hospital.org"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
          </div>

          <div className="sm:col-span-2">
            <label htmlFor="hospital-notes" className="block text-sm font-medium text-slate-700">
              Operational Notes
            </label>
            <textarea
              id="hospital-notes"
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional governance or onboarding notes..."
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
            />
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
            {submitting ? 'Saving...' : isEdit ? 'Save Hospital Changes' : 'Register Hospital'}
          </button>
        </div>
      </form>
    </ModalDialog>
  );
}
