import { Building2, ClipboardCheck, RefreshCw } from 'lucide-react';
import type { HospitalSummary, LiaisonAssignment, UserProfile } from '../../types/auth';
import { DataOriginBadge } from '../common/StatusBadge';

interface LiaisonDashboardHeaderProps {
  mode: 'referring' | 'receiving';
  liaison: UserProfile;
  selectedHospital: HospitalSummary;
  activeAssignments: LiaisonAssignment[];
  loading: boolean;
  onSelectHospital: (hospitalId: string) => void;
  onRefresh: () => void;
}

export function LiaisonDashboardHeader({
  mode,
  liaison,
  selectedHospital,
  activeAssignments,
  loading,
  onSelectHospital,
  onRefresh,
}: LiaisonDashboardHeaderProps) {
  const isReferring = mode === 'referring';
  const currentAssignment = activeAssignments.find(
    (a) => a.hospital_id === selectedHospital.id
  );

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2.5 py-0.5 text-xs font-medium text-clinical-800">
            {isReferring ? (
              <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ClipboardCheck className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            {isReferring ? 'Referring Liaison Workspace' : 'Receiving Liaison Workspace'}
          </div>

          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
              {isReferring ? 'Referring Hospital Dashboard' : 'Receiving Hospital Dashboard'}
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Welcome, <span className="font-medium text-slate-900">{liaison.full_name}</span> (
              {liaison.email}).{' '}
              {isReferring
                ? 'Monitor outgoing patient referrals scoped to your authorized referring facility.'
                : 'Monitor incoming referral requests and review outcomes for your receiving facility.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs text-slate-600">
            <span className="font-medium text-slate-700">
              {isReferring ? 'Referring Hospital:' : 'Receiving Hospital:'}
            </span>
            <span className="rounded-md bg-slate-100 px-2 py-0.5 font-semibold text-slate-900">
              {selectedHospital.name} ({selectedHospital.code})
            </span>
            <span>
              {selectedHospital.city}
              {selectedHospital.region ? `, ${selectedHospital.region}` : ''}
            </span>
            <DataOriginBadge origin={selectedHospital.data_origin} />
            {currentAssignment?.department && (
              <span className="rounded-md bg-clinical-50 px-2 py-0.5 font-medium text-clinical-800">
                Unit: {currentAssignment.department.name}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-col gap-2.5 sm:flex-row sm:items-end">
          {activeAssignments.length > 1 && (
            <div className="min-w-[230px]">
              <label
                htmlFor="liaison-hospital-selector"
                className="block text-xs font-medium text-slate-600"
              >
                Active Hospital Scope
              </label>
              <select
                id="liaison-hospital-selector"
                value={selectedHospital.id}
                onChange={(e) => onSelectHospital(e.target.value)}
                disabled={loading}
                className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20 disabled:opacity-60"
              >
                {activeAssignments.map((assignment) => (
                  <option key={assignment.id} value={assignment.hospital_id}>
                    {assignment.hospital?.code ?? 'HOSP'} —{' '}
                    {assignment.hospital?.name ?? assignment.hospital_id}
                    {assignment.is_primary ? ' (Primary)' : ''}
                  </option>
                ))}
              </select>
            </div>
          )}

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 shadow-sm transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            Refresh
          </button>
        </div>
      </div>
    </section>
  );
}
