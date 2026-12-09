import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { CheckCircle2, Plus, RefreshCw, ShieldAlert } from 'lucide-react';
import {
  createHospitalResource,
  listHospitalResources,
  listScopedHospitalDepartments,
  updateHospitalResource,
} from '../../api/coordination';
import { extractApiErrorMessage } from '../../api/errors';
import { fetchReceivingDashboard } from '../../api/liaison';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import type { LiaisonAssignment } from '../../types/auth';
import type {
  HospitalResourceItem,
  ResourceAvailabilityStatus,
  ResourceType,
  ScopedDepartmentItem,
} from '../../types/coordination';

const RESOURCE_TYPES: ResourceType[] = [
  'BED',
  'ICU_BED',
  'NICU_BED',
  'OPERATING_THEATER',
  'DIAGNOSTIC',
  'EQUIPMENT',
  'BLOOD_BANK',
  'SERVICE',
  'OTHER',
];

const AVAILABILITY_STATUSES: ResourceAvailabilityStatus[] = [
  'AVAILABLE',
  'LIMITED',
  'UNAVAILABLE',
  'MAINTENANCE',
  'UNKNOWN',
];

export function ReceivingResourcesPage() {
  const [assignments, setAssignments] = useState<LiaisonAssignment[]>([]);
  const [hospitalId, setHospitalId] = useState<string>('');
  const [resources, setResources] = useState<HospitalResourceItem[]>([]);
  const [departments, setDepartments] = useState<ScopedDepartmentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(null);

  // Form state for adding new resource
  const [name, setName] = useState('');
  const [resourceType, setResourceType] = useState<ResourceType>('ICU_BED');
  const [departmentId, setDepartmentId] = useState('');
  const [totalCapacity, setTotalCapacity] = useState('');
  const [availableCapacity, setAvailableCapacity] = useState('');
  const [unit, setUnit] = useState('beds');
  const [availabilityStatus, setAvailabilityStatus] = useState<ResourceAvailabilityStatus>('AVAILABLE');
  const [verifyNow, setVerifyNow] = useState(true);

  const loadHospitalInventory = useCallback(async (targetHospId: string) => {
    setLoading(true);
    try {
      const [resList, deptList] = await Promise.all([
        listHospitalResources(targetHospId, true),
        listScopedHospitalDepartments(targetHospId),
      ]);
      setResources(resList);
      setDepartments(deptList);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to load hospital resource inventory.'),
      });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void (async () => {
      try {
        const dash = await fetchReceivingDashboard();
        setAssignments(dash.active_assignments);
        setHospitalId(dash.selected_hospital.id);
        await loadHospitalInventory(dash.selected_hospital.id);
      } catch (err) {
        setFeedback({
          variant: 'error',
          message: extractApiErrorMessage(err, 'Unable to resolve active receiving hospital scope.'),
        });
        setLoading(false);
      }
    })();
  }, [loadHospitalInventory]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!hospitalId || !name.trim()) {
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      const matchedDept = departments.find((d) => d.id === departmentId);
      await createHospitalResource(hospitalId, {
        department_id: departmentId || null,
        specialty_id: matchedDept?.specialty_id ?? null,
        resource_type: resourceType,
        name: name.trim(),
        total_capacity: totalCapacity ? Number(totalCapacity) : null,
        available_capacity: availableCapacity ? Number(availableCapacity) : null,
        unit: unit.trim() || null,
        availability_status: availabilityStatus,
        verify_now: verifyNow,
      });
      setName('');
      setTotalCapacity('');
      setAvailableCapacity('');
      await loadHospitalInventory(hospitalId);
      setFeedback({
        variant: 'success',
        message: 'Hospital resource recorded with explicit verification provenance.',
      });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to save hospital resource.'),
      });
    } finally {
      setSaving(false);
    }
  };

  const handleQuickVerify = async (res: HospitalResourceItem, nextStatus: ResourceAvailabilityStatus) => {
    if (!hospitalId) {
      return;
    }
    setSaving(true);
    setFeedback(null);
    try {
      await updateHospitalResource(hospitalId, res.id, {
        availability_status: nextStatus,
        verify_now: nextStatus !== 'UNKNOWN',
      });
      await loadHospitalInventory(hospitalId);
      setFeedback({ variant: 'success', message: `Updated and attested ${res.name}.` });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Failed to update resource availability.'),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-900">Verified Hospital Resources</h1>
            <p className="mt-1 text-xs text-slate-500">
              Maintain accurate live bed, ICU, equipment, and diagnostic availability used directly by Phase 9 referral matching.
            </p>
          </div>
          {assignments.length > 0 && (
            <select
              aria-label="Select hospital inventory"
              value={hospitalId}
              onChange={(e) => {
                setHospitalId(e.target.value);
                void loadHospitalInventory(e.target.value);
              }}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800"
            >
              {assignments.map((a) => (
                <option key={a.id} value={a.hospital_id}>
                  {a.hospital?.name ?? a.hospital_id} ({a.hospital?.code ?? 'HOSP'})
                </option>
              ))}
            </select>
          )}
        </div>

        <div className="mt-4 flex items-start gap-2 rounded-lg border border-sky-200 bg-sky-50 px-3.5 py-2.5 text-xs text-sky-900">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" aria-hidden="true" />
          <p>
            Only explicitly attested resources marked <strong>Verified</strong> appear as verified capacity to referring hospitals. Unverified items remain flagged as UNKNOWN.
          </p>
        </div>

        {feedback && (
          <div className="mt-4">
            <FeedbackBanner variant={feedback.variant} message={feedback.message} />
          </div>
        )}

        <form onSubmit={(e) => void handleCreate(e)} className="mt-5 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:grid-cols-3">
          <div>
            <label htmlFor="res-name" className="block text-xs font-medium text-slate-700">
              Resource Name *
            </label>
            <input
              id="res-name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Cardiac ICU Beds"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            />
          </div>

          <div>
            <label htmlFor="res-type" className="block text-xs font-medium text-slate-700">
              Resource Type
            </label>
            <select
              id="res-type"
              value={resourceType}
              onChange={(e) => setResourceType(e.target.value as ResourceType)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            >
              {RESOURCE_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="res-dept" className="block text-xs font-medium text-slate-700">
              Department (Optional)
            </label>
            <select
              id="res-dept"
              value={departmentId}
              onChange={(e) => setDepartmentId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            >
              <option value="">Hospital-wide / Unlinked</option>
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="res-avail-cap" className="block text-xs font-medium text-slate-700">
              Available Capacity
            </label>
            <input
              id="res-avail-cap"
              type="number"
              min={0}
              value={availableCapacity}
              onChange={(e) => setAvailableCapacity(e.target.value)}
              placeholder="e.g. 4"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            />
          </div>

          <div>
            <label htmlFor="res-total-cap" className="block text-xs font-medium text-slate-700">
              Total Capacity
            </label>
            <input
              id="res-total-cap"
              type="number"
              min={0}
              value={totalCapacity}
              onChange={(e) => setTotalCapacity(e.target.value)}
              placeholder="e.g. 12"
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            />
          </div>

          <div>
            <label htmlFor="res-status" className="block text-xs font-medium text-slate-700">
              Operational Status
            </label>
            <select
              id="res-status"
              value={availabilityStatus}
              onChange={(e) => setAvailabilityStatus(e.target.value as ResourceAvailabilityStatus)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            >
              {AVAILABILITY_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="res-unit" className="block text-xs font-medium text-slate-700">
              Unit
            </label>
            <input
              id="res-unit"
              value={unit}
              onChange={(e) => setUnit(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
            />
          </div>

          <div className="flex items-end pb-1">
            <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={verifyNow}
                onChange={(e) => setVerifyNow(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-clinical-700"
              />
              <span>Attest &amp; verify live status now</span>
            </label>
          </div>

          <div className="flex items-end justify-end">
            <button
              type="submit"
              disabled={saving || !hospitalId}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-4 py-2 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-60"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{saving ? 'Saving...' : 'Add Resource'}</span>
            </button>
          </div>
        </form>

        <div className="mt-5 overflow-x-auto rounded-lg border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Resource</th>
                <th className="px-4 py-3">Department / Specialty</th>
                <th className="px-4 py-3">Capacity</th>
                <th className="px-4 py-3">Status &amp; Verification</th>
                <th className="px-4 py-3 text-right">Quick Attest</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                    <RefreshCw className="mx-auto h-4 w-4 animate-spin" />
                  </td>
                </tr>
              ) : resources.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-slate-500">
                    No resources registered yet for this hospital.
                  </td>
                </tr>
              ) : (
                resources.map((res) => (
                  <tr key={res.id}>
                    <td className="px-4 py-3">
                      <p className="font-semibold text-slate-900">{res.name}</p>
                      <p className="font-mono text-[11px] text-slate-500">{res.resource_type}</p>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {res.department_name ?? 'Hospital-wide'}
                      {res.specialty_name ? ` · ${res.specialty_name}` : ''}
                    </td>
                    <td className="px-4 py-3 font-mono text-slate-800">
                      {res.available_capacity ?? '?'} / {res.total_capacity ?? '?'} {res.unit ?? ''}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold text-slate-800">
                          {res.availability_status}
                        </span>
                        {res.is_verified ? (
                          <span className="inline-flex items-center gap-1 rounded bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-800">
                            <CheckCircle2 className="h-3 w-3" />
                            Verified
                          </span>
                        ) : (
                          <span className="rounded bg-orange-50 px-2 py-0.5 font-semibold text-orange-800">
                            {res.verification_status}
                          </span>
                        )}
                      </div>
                      {res.verified_at && (
                        <p className="mt-1 text-[11px] text-slate-400">
                          {new Date(res.verified_at).toLocaleString()}
                        </p>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex gap-1.5">
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void handleQuickVerify(res, 'AVAILABLE')}
                          className="rounded border border-emerald-300 bg-emerald-50 px-2 py-1 text-[11px] font-semibold text-emerald-800 hover:bg-emerald-100"
                        >
                          Verify Available
                        </button>
                        <button
                          type="button"
                          disabled={saving}
                          onClick={() => void handleQuickVerify(res, 'UNAVAILABLE')}
                          className="rounded border border-rose-300 bg-rose-50 px-2 py-1 text-[11px] font-semibold text-rose-800 hover:bg-rose-100"
                        >
                          Mark Unavailable
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
