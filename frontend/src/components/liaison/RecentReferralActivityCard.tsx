import { Clock } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { ReferralActivityItem } from '../../types/liaison';
import { ReferralStatusBadge, UrgencyBadge } from './ReferralStatusBadge';

interface RecentReferralActivityCardProps {
  title: string;
  subtitle: string;
  counterpartColumnLabel: string;
  items: ReferralActivityItem[];
  emptyMessage: string;
}

export function RecentReferralActivityCard({
  title,
  subtitle,
  counterpartColumnLabel,
  items,
  emptyMessage,
}: RecentReferralActivityCardProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
        </div>
        <Clock className="h-5 w-5 shrink-0 text-clinical-700" aria-hidden="true" />
      </div>

      {items.length === 0 ? (
        <div className="mt-5 rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-sm text-slate-600">
          {emptyMessage}
        </div>
      ) : (
        <div className="mt-5 overflow-x-auto rounded-lg border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">Referral ID</th>
                <th className="px-4 py-3">{counterpartColumnLabel}</th>
                <th className="px-4 py-3">Specialty &amp; Urgency</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {items.map((item) => {
                const displayTimestamp =
                  item.submitted_at ?? item.updated_at ?? item.created_at;
                return (
                  <tr key={item.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs font-semibold text-clinical-800">
                      <Link to={`/referrals/${item.id}`} className="hover:underline">
                        {item.referral_code}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {item.counterpart_hospital ? (
                        <div>
                          <p className="font-medium text-slate-800">
                            {item.counterpart_hospital.name}
                          </p>
                          <p className="font-mono text-[11px] text-slate-500">
                            {item.counterpart_hospital.code} · {item.counterpart_hospital.city}
                          </p>
                        </div>
                      ) : (
                        <span className="text-slate-400">Destination pending matching</span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-xs">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <UrgencyBadge urgency={item.urgency_level} />
                        <span className="text-slate-600">
                          {item.required_specialty_name ?? 'General coordination'}
                        </span>
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <ReferralStatusBadge status={item.status} />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-500">
                      {new Date(displayTimestamp).toLocaleString()}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
