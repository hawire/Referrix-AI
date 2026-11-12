import { Building2, ClipboardCheck } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';

interface LiaisonPlaceholderPageProps {
  mode: 'referring' | 'receiving';
}

export function LiaisonPlaceholderPage({ mode }: LiaisonPlaceholderPageProps) {
  const { user } = useAuth();
  const isReferring = mode === 'referring';

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-start gap-4">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-clinical-50 text-clinical-700">
            {isReferring ? (
              <Building2 className="h-5 w-5" aria-hidden="true" />
            ) : (
              <ClipboardCheck className="h-5 w-5" aria-hidden="true" />
            )}
          </div>
          <div>
            <h1 className="text-xl font-semibold text-slate-900">
              {isReferring ? 'Referring Hospital Liaison Workspace' : 'Receiving Hospital Liaison Workspace'}
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Signed in as <span className="font-medium text-slate-900">{user?.full_name}</span>
              {user?.primary_hospital ? ` (${user.primary_hospital.name})` : ''}.
            </p>
            <div className="mt-4 rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-4 text-sm text-slate-700">
              {isReferring
                ? 'Your Referring Liaison workspace shell and AI referral assistant workflows will be activated in Phases 5–7.'
                : 'Your Receiving Liaison intake queue, live resource verification, and transfer handover dashboards will be activated in Phases 5 and 10–12.'}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
