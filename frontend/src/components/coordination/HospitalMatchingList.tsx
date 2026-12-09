import { AlertTriangle, Building2, CheckCircle2, Clock, ShieldQuestion } from 'lucide-react';
import type { HospitalMatchCandidate, HospitalMatchResponse } from '../../types/coordination';

interface HospitalMatchingListProps {
  matchResult: HospitalMatchResponse;
  selectedHospitalId?: string | null;
  actionLabel?: string;
  selectingHospitalId?: string | null;
  onSelectHospital: (candidate: HospitalMatchCandidate) => void;
}

const TIER_BADGES: Record<
  HospitalMatchCandidate['availability_tier'],
  { label: string; classes: string }
> = {
  RECOMMENDED_VERIFIED: {
    label: 'Verified Available',
    classes: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  },
  LIMITED_CAPACITY: {
    label: 'Limited Capacity',
    classes: 'border-amber-200 bg-amber-50 text-amber-800',
  },
  UNVERIFIED_CAPACITY: {
    label: 'Capacity Unknown / Unverified',
    classes: 'border-orange-200 bg-orange-50 text-orange-800',
  },
  UNSUITABLE: {
    label: 'Unsuitable / Unavailable',
    classes: 'border-rose-200 bg-rose-50 text-rose-800',
  },
};

export function HospitalMatchingList({
  matchResult,
  selectedHospitalId,
  actionLabel = 'Select Destination',
  selectingHospitalId,
  onSelectHospital,
}: HospitalMatchingListProps) {
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-600">
        <span className="font-semibold text-slate-800">Transparent Matching Weights:</span>{' '}
        Specialty &amp; Department ({matchResult.scoring_methodology.specialty_and_department ?? 40} pts) ·{' '}
        Verified Resources ({matchResult.scoring_methodology.verified_resource_availability ?? 35} pts) ·{' '}
        Facility Capability &amp; Urgency ({matchResult.scoring_methodology.facility_capability_and_urgency ?? 15} pts) ·{' '}
        Location ({matchResult.scoring_methodology.geographic_suitability ?? 10} pts).
      </div>

      {matchResult.candidates.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-5 text-center text-xs text-slate-600">
          No eligible active hospitals matched the current filters. Try including unsuitable options to inspect missing resources.
        </div>
      ) : (
        <div className="space-y-2.5">
          {matchResult.candidates.map((cand) => {
            const tier = TIER_BADGES[cand.availability_tier];
            const isSelected = selectedHospitalId === cand.hospital.id;
            const isBusy = selectingHospitalId === cand.hospital.id;

            return (
              <div
                key={cand.hospital.id}
                className={`rounded-lg border p-3.5 transition-colors ${
                  isSelected
                    ? 'border-clinical-600 bg-clinical-50/40 ring-1 ring-clinical-600/30'
                    : 'border-slate-200 bg-white'
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Building2 className="h-4 w-4 text-clinical-700" aria-hidden="true" />
                      <h4 className="text-sm font-semibold text-slate-900">{cand.hospital.name}</h4>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-700">
                        {cand.hospital.code}
                      </span>
                      <span
                        className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${tier.classes}`}
                      >
                        {tier.label}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-slate-500">
                      {cand.hospital.city}
                      {cand.hospital.region ? `, ${cand.hospital.region}` : ''}
                      {cand.hospital.facility_level ? ` · ${cand.hospital.facility_level}` : ''}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <div className="text-right">
                      <p className="text-xs font-bold text-slate-900">{cand.match_score} / 100</p>
                      <p className="text-[11px] text-slate-500">
                        Spec {cand.factor_breakdown.specialty_department_score} · Res{' '}
                        {cand.factor_breakdown.verified_resource_score}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => onSelectHospital(cand)}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                        isSelected
                          ? 'bg-emerald-700 text-white hover:bg-emerald-800'
                          : 'bg-clinical-700 text-white hover:bg-clinical-800 disabled:opacity-60'
                      }`}
                    >
                      {isBusy ? 'Selecting...' : isSelected ? 'Selected' : actionLabel}
                    </button>
                  </div>
                </div>

                {cand.matching_specialties.length > 0 && (
                  <p className="mt-2 text-xs text-slate-700">
                    <span className="font-semibold">Matching Specialties:</span>{' '}
                    {cand.matching_specialties.join(', ')}
                    {cand.matching_departments.length > 0
                      ? ` (${cand.matching_departments.join(', ')})`
                      : ''}
                  </p>
                )}

                {cand.verified_resources.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {cand.verified_resources.map((res) => (
                      <span
                        key={res.id}
                        className="inline-flex items-center gap-1 rounded border border-emerald-200 bg-emerald-50/70 px-2 py-0.5 text-[11px] text-emerald-900"
                      >
                        <CheckCircle2 className="h-3 w-3 text-emerald-700" aria-hidden="true" />
                        <span>
                          {res.name}: {res.availability_status}
                          {res.available_capacity !== null && res.total_capacity !== null
                            ? ` (${res.available_capacity}/${res.total_capacity} ${res.unit ?? ''})`
                            : ''}
                        </span>
                      </span>
                    ))}
                  </div>
                )}

                {cand.unknown_or_unverified_resources.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {cand.unknown_or_unverified_resources.map((res) => (
                      <span
                        key={res.id}
                        className="inline-flex items-center gap-1 rounded border border-orange-200 bg-orange-50 px-2 py-0.5 text-[11px] text-orange-900"
                      >
                        <ShieldQuestion className="h-3 w-3 text-orange-700" aria-hidden="true" />
                        <span>
                          {res.name}: {res.is_stale ? 'STALE' : res.verification_status} ({res.availability_status})
                        </span>
                      </span>
                    ))}
                  </div>
                )}

                <div className="mt-2 space-y-1 text-[11px]">
                  {cand.match_reasons.map((reason) => (
                    <p key={reason} className="text-slate-600">
                      • {reason}
                    </p>
                  ))}
                  {cand.warnings.map((warn) => (
                    <p key={warn} className="flex items-start gap-1 font-medium text-amber-800">
                      <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
                      <span>{warn}</span>
                    </p>
                  ))}
                  {cand.missing_information.map((miss) => (
                    <p key={miss} className="text-slate-500">
                      Missing info: {miss}
                    </p>
                  ))}
                  <p className="flex items-center gap-1 text-slate-400">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    <span>
                      Resource last updated:{' '}
                      {cand.last_resource_updated_at
                        ? new Date(cand.last_resource_updated_at).toLocaleString()
                        : 'Never recorded'}
                    </span>
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
