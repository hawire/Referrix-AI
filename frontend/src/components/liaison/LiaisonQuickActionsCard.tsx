import { Link } from 'react-router-dom';
import { Activity, ArrowRight, BotMessageSquare, FilePlus2, RefreshCw, ShieldCheck } from 'lucide-react';
import type { HospitalSummary, LiaisonAssignment } from '../../types/auth';

interface LiaisonQuickActionsCardProps {
  mode: 'referring' | 'receiving';
  selectedHospital: HospitalSummary;
  activeAssignments: LiaisonAssignment[];
  loading: boolean;
  onRefresh: () => void;
}

export function LiaisonQuickActionsCard({
  mode,
  selectedHospital,
  activeAssignments,
  loading,
  onRefresh,
}: LiaisonQuickActionsCardProps) {
  const isReferring = mode === 'referring';

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <h2 className="text-base font-semibold text-slate-900">Quick Actions &amp; Scope Summary</h2>
      <p className="mt-1 text-xs text-slate-500">
        Operational shortcuts and active hospital assignment context for your session.
      </p>

      <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Link
          to="/referring/create"
          className="flex items-center justify-between rounded-lg border border-emerald-600/30 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-950 transition-colors hover:bg-emerald-100/70"
        >
          <span className="flex items-center gap-2.5">
            <FilePlus2 className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <span>Create Referral Manually</span>
          </span>
          <ArrowRight className="h-4 w-4 text-emerald-700" aria-hidden="true" />
        </Link>

        <Link
          to={isReferring ? '/referring/assistant' : '/receiving/assistant'}
          className="flex items-center justify-between rounded-lg border border-clinical-600/30 bg-clinical-50 px-4 py-3 text-sm font-medium text-clinical-900 transition-colors hover:bg-clinical-100/70"
        >
          <span className="flex items-center gap-2.5">
            <BotMessageSquare className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>{isReferring ? 'AI Referral Assistant (Optional)' : 'AI Intake Assistant'}</span>
          </span>
          <ArrowRight className="h-4 w-4 text-clinical-700" aria-hidden="true" />
        </Link>

        <Link
          to={isReferring ? '/referring/referrals' : '/receiving/referrals'}
          className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-medium text-slate-800 transition-colors hover:border-clinical-600/40 hover:bg-clinical-50/40"
        >
          <span className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>{isReferring ? 'Outgoing Referrals' : 'Incoming Referrals'}</span>
          </span>
          <ArrowRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
        </Link>

        <Link
          to={isReferring ? '/receiving' : '/referring'}
          className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-medium text-slate-800 transition-colors hover:border-clinical-600/40 hover:bg-clinical-50/40"
        >
          <span className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>{isReferring ? 'Receiving Dashboard' : 'Referring Dashboard'}</span>
          </span>
          <ArrowRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
        </Link>

        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-left text-sm font-medium text-slate-800 transition-colors hover:border-clinical-600/40 hover:bg-clinical-50/40 disabled:opacity-60"
        >
          <span className="flex items-center gap-2.5">
            <RefreshCw className={`h-4 w-4 text-clinical-700 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Sync Hospital Metrics</span>
          </span>
          <ArrowRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
        </button>

        <Link
          to="/health"
          className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-sm font-medium text-slate-800 transition-colors hover:border-clinical-600/40 hover:bg-clinical-50/40"
        >
          <span className="flex items-center gap-2.5">
            <Activity className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>View Platform Health</span>
          </span>
          <ArrowRight className="h-4 w-4 text-slate-400" aria-hidden="true" />
        </Link>
      </div>

      <div className="mt-5 rounded-lg border border-slate-200 bg-slate-50/80 p-4 text-xs text-slate-600">
        <div className="flex items-center gap-1.5 font-semibold text-slate-800">
          <ShieldCheck className="h-4 w-4 text-clinical-700" aria-hidden="true" />
          <span>Active Assignment &amp; Operational Scope</span>
        </div>
        <p className="mt-1.5 leading-relaxed">
          You currently hold <span className="font-semibold text-slate-900">{activeAssignments.length}</span>{' '}
          active hospital assignment
          {activeAssignments.length === 1 ? '' : 's'} with full referring and receiving capabilities. Active view is scoped strictly to{' '}
          <span className="font-semibold text-slate-900">{selectedHospital.name}</span>.
        </p>
        <p className="mt-1.5 text-slate-500">
          {isReferring
            ? 'AI conversation, structured extraction, A4 PDF generation, verified hospital matching, submission, and alternative rerouting are active.'
            : 'AI intake assistant, verified hospital resource inventory, referral review decisions, appointments, and transfer handover are active.'}
        </p>
      </div>
    </section>
  );
}
