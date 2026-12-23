import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ClipboardList, FilePlus2, RefreshCw, Search } from 'lucide-react';
import { listReferrals } from '../../api/coordination';
import { extractApiErrorMessage } from '../../api/errors';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { ReferralStatusBadge, UrgencyBadge } from '../../components/liaison/ReferralStatusBadge';
import type { ReferralListResponse } from '../../types/coordination';

interface ReferralsListPageProps {
  mode: 'referring' | 'receiving';
}

const STATUS_FILTER_OPTIONS = [
  { value: '', label: 'All Statuses' },
  { value: 'REFERRAL_SUBMITTED', label: 'Submitted' },
  { value: 'RECEIVING_HOSPITAL_REVIEW', label: 'Under Review' },
  { value: 'ADDITIONAL_INFO_REQUESTED', label: 'Additional Info Requested' },
  { value: 'ACCEPTED', label: 'Accepted' },
  { value: 'REJECTED', label: 'Rejected' },
  { value: 'APPOINTMENT_CONFIRMED', label: 'Appointment Confirmed' },
  { value: 'TRANSFER_COORDINATED', label: 'Transfer Coordinated' },
  { value: 'HANDOVER', label: 'Handover' },
  { value: 'COMPLETED', label: 'Completed' },
  { value: 'CANCELLED', label: 'Cancelled' },
];

export function ReferralsListPage({ mode }: ReferralsListPageProps) {
  const [data, setData] = useState<ReferralListResponse | null>(null);
  const [hospitalId, setHospitalId] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [search, setSearch] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const isReferring = mode === 'referring';

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listReferrals({
        hospital_id: hospitalId || undefined,
        scope: isReferring ? 'REFERRING' : 'RECEIVING',
        status: statusFilter || undefined,
        search: search.trim() || undefined,
        limit: 50,
      });
      setData(res);
      if (!hospitalId && res.selected_hospital) {
        setHospitalId(res.selected_hospital.id);
      }
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to load referrals.'));
    } finally {
      setLoading(false);
    }
  }, [hospitalId, isReferring, statusFilter, search]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <ClipboardList className="h-5 w-5 text-clinical-700" aria-hidden="true" />
              <h1 className="text-xl font-semibold text-slate-900">
                {isReferring ? 'Outgoing Referrals' : 'Incoming Referrals'}
              </h1>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {isReferring
                ? 'Track submitted referrals, respond to clarifications, coordinate alternatives, and follow transfers.'
                : 'Review incoming referral packets routed to your hospital, record decisions, schedule appointments, and confirm handover.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isReferring ? (
              <Link
                to="/referring/create"
                className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800"
              >
                <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Create Referral</span>
              </Link>
            ) : (
              <Link
                to="/referring/referrals"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <span>Outgoing Referrals</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            )}
            {isReferring && (
              <Link
                to="/receiving/referrals"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <span>Incoming Referrals</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            )}
          </div>

          {data && data.active_assignments.length > 0 && (
            <div className="flex items-center gap-2">
              <label htmlFor="referrals-hospital-select" className="text-xs font-medium text-slate-600">
                Hospital Scope
              </label>
              <select
                id="referrals-hospital-select"
                value={hospitalId}
                onChange={(e) => setHospitalId(e.target.value)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-clinical-600 focus:outline-none"
              >
                {data.active_assignments.map((a) => (
                  <option key={a.id} value={a.hospital_id}>
                    {a.hospital?.name ?? a.hospital_id} ({a.hospital?.code ?? 'HOSP'})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by REF code or clinical summary..."
              className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter referrals by status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-800 focus:border-clinical-600 focus:outline-none"
          >
            {STATUS_FILTER_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={() => void loadList()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>

        {error && (
          <div className="mt-4">
            <FeedbackBanner variant="error" message={error} />
          </div>
        )}

        {!loading && data && data.items.length === 0 ? (
          <div className="mt-5 rounded-lg border border-dashed border-slate-300 bg-slate-50 p-8 text-center text-sm text-slate-600">
            {isReferring
              ? 'No outgoing referrals submitted yet from this hospital. Create a referral manually or use the optional AI Assistant.'
              : 'No incoming referrals currently routed to this hospital.'}
          </div>
        ) : (
          <div className="mt-5 overflow-x-auto rounded-lg border border-slate-200">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-4 py-3">Referral Code</th>
                  <th className="px-4 py-3">{isReferring ? 'Destination Hospital' : 'Referring Hospital'}</th>
                  <th className="px-4 py-3">Specialty &amp; Urgency</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Submitted</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                {(data?.items ?? []).map((item) => {
                  const counterpart = isReferring
                    ? item.current_receiving_hospital
                    : item.referring_hospital;
                  return (
                    <tr key={item.id} className="hover:bg-slate-50">
                      <td className="px-4 py-3 font-mono font-semibold text-slate-900">
                        <div>{item.referral_code}</div>
                        <div className="font-sans text-[11px] font-normal text-slate-500">
                          {item.patient_synthetic_ref}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        {counterpart ? (
                          <div>
                            <p className="font-medium text-slate-800">{counterpart.name}</p>
                            <p className="font-mono text-[11px] text-slate-500">
                              {counterpart.code} · {counterpart.city}
                            </p>
                          </div>
                        ) : (
                          <span className="text-slate-400">Unassigned</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <UrgencyBadge urgency={item.urgency_level} />
                          <span className="text-slate-700">
                            {item.required_specialty_name ?? 'General coordination'}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <ReferralStatusBadge status={item.status} />
                      </td>
                      <td className="px-4 py-3 text-slate-500">
                        {item.submitted_at ? new Date(item.submitted_at).toLocaleString() : 'Draft'}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          to={`/referrals/${item.id}`}
                          state={{ fromScope: isReferring ? 'REFERRING' : 'RECEIVING' }}
                          className="inline-flex items-center gap-1 rounded-lg bg-clinical-50 px-2.5 py-1 font-semibold text-clinical-800 hover:bg-clinical-100"
                        >
                          <span>Open Workspace</span>
                          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
