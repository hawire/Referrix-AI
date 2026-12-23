import { AlertTriangle, CheckCircle2, Clock, FlaskConical, HelpCircle } from 'lucide-react';
import type { VerificationFreshnessStatus } from '../../types/ai';

interface VerificationStyle {
  label: string;
  shortNote: string;
  classes: string;
  icon: typeof CheckCircle2;
}

export const VERIFICATION_STYLES: Record<VerificationFreshnessStatus, VerificationStyle> = {
  VERIFIED: {
    label: 'Verified · Current',
    shortNote: 'Operational capacity verified recently.',
    classes: 'border-emerald-200 bg-emerald-50 text-emerald-800',
    icon: CheckCircle2,
  },
  STALE: {
    label: 'Stale · Outdated',
    shortNote: 'Verification is outdated — confirm current availability before transfer.',
    classes: 'border-amber-300 bg-amber-50 text-amber-900',
    icon: Clock,
  },
  UNVERIFIED: {
    label: 'Unverified',
    shortNote: 'Unverified record — capacity is not confirmed.',
    classes: 'border-orange-300 bg-orange-50 text-orange-900',
    icon: AlertTriangle,
  },
  DEMO_ONLY: {
    label: 'Demo Data Only',
    shortNote: 'Demonstration seed data — do not treat as live operational capacity.',
    classes: 'border-violet-300 bg-violet-50 text-violet-900',
    icon: FlaskConical,
  },
  UNKNOWN: {
    label: 'Unknown',
    shortNote: 'Availability status unknown — cannot be treated as verified.',
    classes: 'border-slate-300 bg-slate-100 text-slate-700',
    icon: HelpCircle,
  },
};

export function VerificationStatusBadge({
  status,
  showHint = false,
}: {
  status: VerificationFreshnessStatus;
  showHint?: boolean;
}) {
  const meta = VERIFICATION_STYLES[status] ?? VERIFICATION_STYLES.UNKNOWN;
  const Icon = meta.icon;

  return (
    <span
      title={meta.shortNote}
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${meta.classes}`}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{meta.label}</span>
      {showHint && <span className="font-normal opacity-90">· {meta.shortNote}</span>}
    </span>
  );
}
