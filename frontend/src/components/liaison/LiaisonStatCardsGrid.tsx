export interface StatCardItem {
  label: string;
  value: number;
  helper: string;
  tone?: 'neutral' | 'amber' | 'emerald' | 'rose' | 'clinical';
}

const TONE_CLASSES: Record<NonNullable<StatCardItem['tone']>, string> = {
  neutral: 'text-slate-900',
  amber: 'text-amber-700',
  emerald: 'text-emerald-700',
  rose: 'text-rose-700',
  clinical: 'text-clinical-700',
};

export function LiaisonStatCardsGrid({
  items,
  ariaLabel,
}: {
  items: StatCardItem[];
  ariaLabel: string;
}) {
  return (
    <section
      aria-label={ariaLabel}
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5"
    >
      {items.map((item) => (
        <div
          key={item.label}
          className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
        >
          <p className="text-xs font-medium uppercase tracking-wider text-slate-500">
            {item.label}
          </p>
          <p
            className={`mt-2 text-3xl font-semibold ${
              TONE_CLASSES[item.tone ?? 'neutral']
            }`}
          >
            {item.value}
          </p>
          <p className="mt-1 text-xs text-slate-500">{item.helper}</p>
        </div>
      ))}
    </section>
  );
}
