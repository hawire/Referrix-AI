import type { ReferralStatus, UrgencyLevel } from '../../types/liaison';

const STATUS_BADGE_MAP: Record<ReferralStatus, { label: string; className: string }> = {
  CONVERSATION_STARTED: {
    label: 'Conversation Started',
    className: 'bg-slate-100 text-slate-700',
  },
  INFORMATION_COLLECTION: {
    label: 'Collecting Information',
    className: 'bg-slate-100 text-slate-700',
  },
  INFORMATION_VALIDATION: {
    label: 'Validating Details',
    className: 'bg-slate-100 text-slate-700',
  },
  REFERRAL_DRAFT: {
    label: 'Draft',
    className: 'bg-slate-100 text-slate-700',
  },
  DOCUMENT_GENERATION: {
    label: 'Generating Document',
    className: 'bg-slate-100 text-slate-700',
  },
  DOCUMENT_PREVIEW: {
    label: 'Document Preview',
    className: 'bg-slate-100 text-slate-700',
  },
  HOSPITAL_MATCHING: {
    label: 'Hospital Matching',
    className: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
  },
  LIAISON_CONFIRMATION: {
    label: 'Awaiting Confirmation',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
  },
  REFERRAL_SUBMITTED: {
    label: 'Submitted',
    className: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
  },
  RECEIVING_HOSPITAL_REVIEW: {
    label: 'Under Review',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
  },
  ADDITIONAL_INFO_REQUESTED: {
    label: 'Info Requested',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
  },
  ALTERNATIVE_COORDINATION: {
    label: 'Alternative Coordination',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
  },
  ACCEPTED: {
    label: 'Accepted',
    className: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
  },
  APPOINTMENT_CONFIRMED: {
    label: 'Appointment Confirmed',
    className: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
  },
  TRANSFER_COORDINATED: {
    label: 'Transfer Coordinated',
    className: 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20',
  },
  HANDOVER: {
    label: 'Handover',
    className: 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20',
  },
  COMPLETED: {
    label: 'Completed',
    className: 'bg-emerald-700 text-white',
  },
  REJECTED: {
    label: 'Rejected',
    className: 'bg-rose-50 text-rose-800 ring-1 ring-rose-600/20',
  },
  CANCELLED: {
    label: 'Cancelled',
    className: 'bg-slate-200 text-slate-700',
  },
};

const URGENCY_BADGE_MAP: Record<UrgencyLevel, { label: string; className: string }> = {
  ROUTINE: { label: 'Routine', className: 'bg-slate-100 text-slate-700' },
  URGENT: { label: 'Urgent', className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20' },
  EMERGENCY: { label: 'Emergency', className: 'bg-rose-50 text-rose-800 ring-1 ring-rose-600/20' },
  CRITICAL: { label: 'Critical', className: 'bg-rose-700 text-white' },
};

export function ReferralStatusBadge({ status }: { status: ReferralStatus }) {
  const meta = STATUS_BADGE_MAP[status] ?? {
    label: status,
    className: 'bg-slate-100 text-slate-700',
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${meta.className}`}
    >
      {meta.label}
    </span>
  );
}

export function UrgencyBadge({ urgency }: { urgency: UrgencyLevel }) {
  const meta = URGENCY_BADGE_MAP[urgency] ?? {
    label: urgency,
    className: 'bg-slate-100 text-slate-700',
  };
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${meta.className}`}
    >
      {meta.label}
    </span>
  );
}
