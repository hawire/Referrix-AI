import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { BotMessageSquare, FilePlus2, Info, RefreshCw } from 'lucide-react';
import { fetchReferringDashboard } from '../../api/liaison';
import { extractApiErrorMessage } from '../../api/errors';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { LiaisonDashboardHeader } from '../../components/liaison/LiaisonDashboardHeader';
import { LiaisonQuickActionsCard } from '../../components/liaison/LiaisonQuickActionsCard';
import {
  LiaisonStatCardsGrid,
  type StatCardItem,
} from '../../components/liaison/LiaisonStatCardsGrid';
import { RecentReferralActivityCard } from '../../components/liaison/RecentReferralActivityCard';
import { StatusDistributionCard } from '../../components/liaison/StatusDistributionCard';
import type { ReferringDashboardResponse } from '../../types/liaison';

export function ReferringDashboardPage() {
  const [dashboard, setDashboard] = useState<ReferringDashboardResponse | null>(null);
  const [selectedHospitalId, setSelectedHospitalId] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);

  const loadDashboard = useCallback(async (hospitalId?: string) => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchReferringDashboard(
        hospitalId ? { hospital_id: hospitalId } : undefined
      );
      if (seq === requestSeqRef.current) {
        setDashboard(data);
        setSelectedHospitalId(data.selected_hospital.id);
      }
    } catch (err) {
      if (seq === requestSeqRef.current) {
        setError(extractApiErrorMessage(err, 'Unable to load Referring Liaison dashboard.'));
      }
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  const handleSelectHospital = (nextHospitalId: string) => {
    setSelectedHospitalId(nextHospitalId);
    void loadDashboard(nextHospitalId);
  };

  if (loading && !dashboard) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm"
      >
        <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
        <span>Loading referring hospital dashboard metrics...</span>
      </div>
    );
  }

  if (error && !dashboard) {
    return (
      <div className="space-y-4">
        <FeedbackBanner variant="error" message={error} />
        <button
          type="button"
          onClick={() => void loadDashboard(selectedHospitalId)}
          className="inline-flex items-center gap-2 rounded-lg bg-clinical-700 px-4 py-2 text-sm font-semibold text-white hover:bg-clinical-800"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry
        </button>
      </div>
    );
  }

  if (!dashboard) {
    return null;
  }

  const statItems: StatCardItem[] = [
    {
      label: 'Total Referrals',
      value: dashboard.stats.total_referrals,
      helper: 'All initiated hospital referrals',
      tone: 'neutral',
    },
    {
      label: 'Pending Referrals',
      value: dashboard.stats.pending_referrals,
      helper: 'In preparation or under review',
      tone: 'amber',
    },
    {
      label: 'Accepted Referrals',
      value: dashboard.stats.accepted_referrals,
      helper: 'Approved for coordination',
      tone: 'clinical',
    },
    {
      label: 'Rejected Referrals',
      value: dashboard.stats.rejected_referrals,
      helper: 'Declined by receiving facility',
      tone: 'rose',
    },
    {
      label: 'Completed Referrals',
      value: dashboard.stats.completed_referrals,
      helper: 'Handover finalized',
      tone: 'emerald',
    },
  ];

  return (
    <div className="space-y-6">
      <LiaisonDashboardHeader
        mode="referring"
        liaison={dashboard.liaison}
        selectedHospital={dashboard.selected_hospital}
        activeAssignments={dashboard.active_assignments}
        loading={loading}
        onSelectHospital={handleSelectHospital}
        onRefresh={() => void loadDashboard(selectedHospitalId)}
      />

      <section
        aria-label="Referral creation options"
        className="flex flex-col gap-4 rounded-xl border border-clinical-200 bg-gradient-to-r from-clinical-50 to-white p-5 shadow-sm sm:flex-row sm:items-center sm:justify-between"
      >
        <div>
          <h2 className="text-base font-semibold text-slate-900">Start a Patient Referral</h2>
          <p className="mt-0.5 text-xs text-slate-600">
            Create referrals directly via the structured manual form (works anytime without AI), or optionally use the AI Assistant.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <Link
            to="/referring/create"
            className="inline-flex items-center gap-2 rounded-lg bg-clinical-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-clinical-800"
          >
            <FilePlus2 className="h-4 w-4" aria-hidden="true" />
            <span>Create Referral</span>
          </Link>
          <Link
            to="/referring/assistant"
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-3.5 py-2.5 text-xs font-semibold text-slate-700 transition-colors hover:border-clinical-600 hover:text-clinical-800"
          >
            <BotMessageSquare className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span>Create Referral with AI Assistant (Optional)</span>
          </Link>
        </div>
      </section>

      {error && (
        <FeedbackBanner
          variant="error"
          message={error}
          onDismiss={() => setError(null)}
        />
      )}

      {dashboard.availability_notice && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-900"
        >
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-700" aria-hidden="true" />
          <span>{dashboard.availability_notice}</span>
        </div>
      )}

      <LiaisonStatCardsGrid
        items={statItems}
        ariaLabel="Referring hospital referral statistics"
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <StatusDistributionCard
          title="Referral Status Distribution"
          subtitle={`Stage breakdown across referrals initiated by ${dashboard.selected_hospital.code}.`}
          distribution={dashboard.status_distribution}
          totalCount={dashboard.stats.total_referrals}
          emptyMessage="No outgoing referral status data is available for this hospital yet."
        />

        <LiaisonQuickActionsCard
          mode="referring"
          selectedHospital={dashboard.selected_hospital}
          activeAssignments={dashboard.active_assignments}
          loading={loading}
          onRefresh={() => void loadDashboard(selectedHospitalId)}
        />
      </div>

      <RecentReferralActivityCard
        title="Recent Outgoing Referral Activity"
        subtitle={`Latest referral updates initiated from ${dashboard.selected_hospital.name}.`}
        counterpartColumnLabel="Receiving Hospital"
        items={dashboard.recent_activity}
        emptyMessage="No outgoing referral activity has been recorded for this hospital yet."
      />
    </div>
  );
}
