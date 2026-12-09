import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  Clock,
  HelpCircle,
  UserCheck,
} from 'lucide-react';
import type { DraftExtractionStatus, FieldVerificationStatus } from '../../types/extraction';

const FIELD_STATUS_META: Record<
  FieldVerificationStatus,
  { label: string; className: string; Icon: typeof Bot }
> = {
  AI_EXTRACTED: {
    label: 'AI Extracted',
    className: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
    Icon: Bot,
  },
  MISSING: {
    label: 'Missing Info',
    className: 'bg-slate-100 text-slate-700 ring-1 ring-slate-300',
    Icon: HelpCircle,
  },
  NEEDS_VERIFICATION: {
    label: 'Needs Verification',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/25',
    Icon: AlertCircle,
  },
  CONFLICTING: {
    label: 'Conflicting Info',
    className: 'bg-rose-50 text-rose-800 ring-1 ring-rose-600/25',
    Icon: AlertTriangle,
  },
  HUMAN_VERIFIED: {
    label: 'Human Verified',
    className: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
    Icon: CheckCircle2,
  },
  HUMAN_CORRECTED: {
    label: 'Human Corrected',
    className: 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/25',
    Icon: UserCheck,
  },
};

export function FieldStatusBadge({ status }: { status: FieldVerificationStatus }) {
  const meta = FIELD_STATUS_META[status];
  const Icon = meta.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${meta.className}`}
    >
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}

const DRAFT_STATUS_META: Record<
  DraftExtractionStatus,
  { label: string; className: string; Icon: typeof Clock }
> = {
  PENDING: {
    label: 'Extraction Pending',
    className: 'bg-slate-100 text-slate-700 ring-1 ring-slate-300',
    Icon: Clock,
  },
  EXTRACTED: {
    label: 'Extracted (Draft)',
    className: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
    Icon: Bot,
  },
  NEEDS_VERIFICATION: {
    label: 'Needs Review',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/25',
    Icon: AlertCircle,
  },
  HAS_CONFLICTS: {
    label: 'Has Conflicts',
    className: 'bg-rose-50 text-rose-800 ring-1 ring-rose-600/25',
    Icon: AlertTriangle,
  },
  HUMAN_VERIFIED: {
    label: 'Human Verified Draft',
    className: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
    Icon: CheckCircle2,
  },
};

export function DraftStatusBadge({ status }: { status: DraftExtractionStatus }) {
  const meta = DRAFT_STATUS_META[status];
  const Icon = meta.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${meta.className}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}
