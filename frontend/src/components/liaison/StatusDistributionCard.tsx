import { BarChart3 } from 'lucide-react';
import type { ReferralStatusCount } from '../../types/liaison';

interface StatusDistributionCardProps {
  title: string;
  subtitle: string;
  distribution: ReferralStatusCount[];
  totalCount: number;
  emptyMessage: string;
}

export function StatusDistributionCard({
  title,
  subtitle,
  distribution,
  totalCount,
  emptyMessage,
}: StatusDistributionCardProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          <p className="mt-1 text-xs text-slate-500">{subtitle}</p>
        </div>
        <BarChart3 className="h-5 w-5 shrink-0 text-clinical-700" aria-hidden="true" />
      </div>

      {distribution.length === 0 ? (
        <div className="mt-5 rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-sm text-slate-600">
          {emptyMessage}
        </div>
      ) : (
        <ul className="mt-5 space-y-3" aria-label={title}>
          {distribution.map((item) => {
            const pct = totalCount > 0 ? Math.round((item.count / totalCount) * 100) : 0;
            return (
              <li key={item.status} className="space-y-1.5">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-800">{item.label}</span>
                  <span className="font-semibold text-slate-700">
                    {item.count} ({pct}%)
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-clinical-600 transition-all"
                    style={{ width: `${Math.max(pct, 4)}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
