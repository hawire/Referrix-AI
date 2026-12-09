import type { DataOrigin, LiaisonRole, UserRole } from '../../types/auth';

export function ActiveStatusBadge({
  isActive,
  activeLabel = 'Active',
  inactiveLabel = 'Inactive',
}: {
  isActive: boolean;
  activeLabel?: string;
  inactiveLabel?: string;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
        isActive
          ? 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20'
          : 'bg-slate-100 text-slate-600 ring-1 ring-slate-300'
      }`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${isActive ? 'bg-emerald-600' : 'bg-slate-400'}`}
        aria-hidden="true"
      />
      {isActive ? activeLabel : inactiveLabel}
    </span>
  );
}

const ORIGIN_STYLES: Record<DataOrigin, { label: string; className: string }> = {
  DEMO_SEED: {
    label: 'Demo Seed',
    className: 'bg-amber-50 text-amber-800 ring-1 ring-amber-600/20',
  },
  ADMIN_REGISTERED: {
    label: 'Admin Registered',
    className: 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20',
  },
  VERIFIED_OPERATIONAL: {
    label: 'Verified Operational',
    className: 'bg-emerald-50 text-emerald-800 ring-1 ring-emerald-600/20',
  },
};

export function DataOriginBadge({ origin }: { origin: DataOrigin }) {
  const style = ORIGIN_STYLES[origin];
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium ${style.className}`}
    >
      {style.label}
    </span>
  );
}

const USER_ROLE_LABELS: Record<UserRole, { label: string; className: string }> = {
  SUPER_ADMIN: {
    label: 'Super Admin',
    className: 'bg-slate-900 text-white',
  },
  REFERRING_LIAISON: {
    label: 'Referring Liaison',
    className: 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20',
  },
  RECEIVING_LIAISON: {
    label: 'Receiving Liaison',
    className: 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20',
  },
};

export function UserRoleBadge({ role }: { role: UserRole }) {
  const meta = USER_ROLE_LABELS[role];
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${meta.className}`}
    >
      {meta.label}
    </span>
  );
}

export function LiaisonRoleBadge({ role }: { role: LiaisonRole }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${
        role === 'REFERRING'
          ? 'bg-clinical-50 text-clinical-800 ring-1 ring-clinical-600/20'
          : 'bg-sky-50 text-sky-800 ring-1 ring-sky-600/20'
      }`}
    >
      {role === 'REFERRING' ? 'Referring' : 'Receiving'}
    </span>
  );
}

export function PrimaryBadge({ isPrimary }: { isPrimary: boolean }) {
  if (!isPrimary) {
    return (
      <span className="inline-flex items-center rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
        Secondary
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-clinical-700 px-2 py-0.5 text-[11px] font-medium text-white">
      Primary
    </span>
  );
}
