import { useCallback, useEffect, useRef, useState } from 'react';
import { Info, RefreshCw } from 'lucide-react';
import { fetchReceivingDashboard } from '../../api/liaison';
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
import type { ReceivingDashboardResponse } from '../../types/liaison';

export function ReceivingDashboardPage() {
  const [dashboard, setDashboard] = useState<ReceivingDashboardResponse | null>(null);
  const [selectedHospitalId, setSelectedHospitalId] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeqRef = useRef(0);

  const loadDashboard = useCallback(async (hospitalId?: string) => {
    const seq = ++requestSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchReceivingDashboard(
        hospitalId ? { hospital_id: hospitalId } : undefined
      );
      if (seq === requestSeqRef.current) {
        setDashboard(data);
        setSelectedHospitalId(data.selected_hospital.id);
      }
    } catch (err) {
      if (seq === requestSeqRef.current) {
        setError(extractApiErrorMessage(err, 'Unable to load Receiving Liaison dashboard.'));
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
        <span>Loading receiving hospital intake dashboard...</span>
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
      label: 'Total Incoming Referrals',
      value: dashboard.stats.total_incoming_referrals,
      helper: 'Routed to your facility',
      tone: 'neutral',
    },
    {
      label: 'Pending Incoming',
      value: dashboard.stats.pending_incoming_referrals,
      helper: 'Submitted or awaiting review',
      tone: 'amber',
    },
    {
      label: 'Accepted Referrals',
      value: dashboard.stats.accepted_referrals,
      helper: 'Approved for intake',
      tone: 'clinical',
    },
    {
      label: 'Rejected Referrals',
      value: dashboard.stats.rejected_referrals,
      helper: 'Declined at intake',
      tone: 'rose',
    },
    {
      label: 'Completed Referrals',
      value: dashboard.stats.completed_referrals,
      helper: 'Intake & handover finalized',
      tone: 'emerald',
    },
  ];

  return (
    <div className="space-y-6">
      <LiaisonDashboardHeader
        mode="receiving"
        liaison={dashboard.liaison}
        selectedHospital={dashboard.selected_hospital}
        activeAssignments={dashboard.active_assignments}
        loading={loading}
        onSelectHospital={handleSelectHospital}
        onRefresh={() => void loadDashboard(selectedHospitalId)}
      />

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
        ariaLabel="Receiving hospital incoming referral statistics"
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <StatusDistributionCard
          title="Incoming Referral Status Overview"
          subtitle={`Stage distribution across referrals routed to ${dashboard.selected_hospital.code}.`}
          distribution={dashboard.status_distribution}
          totalCount={dashboard.stats.total_incoming_referrals}
          emptyMessage="No incoming referral status data is available for this hospital yet."
        />

        <LiaisonQuickActionsCard
          mode="receiving"
          selectedHospital={dashboard.selected_hospital}
          activeAssignments={dashboard.active_assignments}
          loading={loading}
          onRefresh={() => void loadDashboard(selectedHospitalId)}
        />
      </div>

      <RecentReferralActivityCard
        title="Recent Incoming Referral Activity"
        subtitle={`Latest incoming patient referrals assigned to ${dashboard.selected_hospital.name}.`}
        counterpartColumnLabel="Referring Hospital"
        items={dashboard.recent_activity}
        emptyMessage="No incoming referral activity has been routed to this hospital yet."
      />
    </div>
  );
}
