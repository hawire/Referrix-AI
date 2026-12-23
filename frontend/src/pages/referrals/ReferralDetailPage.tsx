import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import {
  Ambulance,
  ArrowLeft,
  Building2,
  CalendarClock,
  CheckCircle2,
  Download,
  Eye,
  FileText,
  History,
  RefreshCw,
  Send,
  X,
  XCircle,
} from 'lucide-react';
import {
  cancelReferral,
  createReferralAppointment,
  createReferralTransfer,
  downloadDocumentBlob,
  getAlternativeCandidates,
  getReferralDetail,
  listScopedHospitalDepartments,
  markReferralUnderReview,
  provideReferralInfo,
  recordReceivingDecision,
  rerouteReferral,
  updateReferralAppointment,
  updateReferralTransfer,
} from '../../api/coordination';
import { extractApiErrorMessage } from '../../api/errors';
import { useAuth } from '../../auth/AuthContext';
import { ConfirmDialog } from '../../components/common/ConfirmDialog';
import { FeedbackBanner } from '../../components/common/FeedbackBanner';
import { HospitalMatchingList } from '../../components/coordination/HospitalMatchingList';
import { ReferralStatusBadge, UrgencyBadge } from '../../components/liaison/ReferralStatusBadge';
import type {
  AlternativeMatchResponse,
  AppointmentItem,
  HospitalMatchCandidate,
  ReferralDetail,
  ScopedDepartmentItem,
  TransferStatus,
} from '../../types/coordination';

export function ReferralDetailPage() {
  const { referralId } = useParams<{ referralId: string }>();
  const location = useLocation();
  const { user } = useAuth();
  const [referral, setReferral] = useState<ReferralDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(null);

  // Document preview
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  // Receiving decision inputs
  const [decisionReason, setDecisionReason] = useState('');
  const [confirmRejectOpen, setConfirmRejectOpen] = useState(false);

  // Referring clarification & alternative routing inputs
  const [clarificationNote, setClarificationNote] = useState('');
  const [cancelReason, setCancelReason] = useState('');
  const [confirmCancelOpen, setConfirmCancelOpen] = useState(false);
  const [alternatives, setAlternatives] = useState<AlternativeMatchResponse | null>(null);
  const [rerouteCandidate, setRerouteCandidate] = useState<HospitalMatchCandidate | null>(null);
  const [rerouteReason, setRerouteReason] = useState('');

  // Appointments form (Receiving Liaison)
  const [departments, setDepartments] = useState<ScopedDepartmentItem[]>([]);
  const [apptDeptId, setApptDeptId] = useState('');
  const [apptStart, setApptStart] = useState('');
  const [apptEnd, setApptEnd] = useState('');
  const [apptLocation, setApptLocation] = useState('');
  const [apptClinician, setApptClinician] = useState('');
  const [apptConfirm, setApptConfirm] = useState(true);

  // Transfer form & handover notes
  const [transportMode, setTransportMode] = useState('ALS Ambulance');
  const [escortDetails, setEscortDetails] = useState('');
  const [handoverNotes, setHandoverNotes] = useState('');

  const loadDetail = useCallback(async () => {
    if (!referralId) {
      return;
    }
    setLoading(true);
    try {
      const detail = await getReferralDetail(referralId);
      setReferral(detail);
      if (detail.current_receiving_hospital?.id) {
        const depts = await listScopedHospitalDepartments(detail.current_receiving_hospital.id).catch(
          () => []
        );
        setDepartments(depts);
      }
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to load referral details.'),
      });
    } finally {
      setLoading(false);
    }
  }, [referralId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const handleDownloadOrPreview = async (docId: string, refCode: string, version: number, inline: boolean) => {
    setBusy(true);
    setFeedback(null);
    try {
      const blob = await downloadDocumentBlob(docId, inline);
      if (inline) {
        if (previewUrl) {
          URL.revokeObjectURL(previewUrl);
        }
        setPreviewUrl(URL.createObjectURL(blob));
      } else {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `referrix-referral-${refCode}-v${version}.pdf`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
      }
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Failed to download PDF packet.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (fn: () => Promise<ReferralDetail>, successMessage: string) => {
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await fn();
      setReferral(updated);
      setFeedback({ variant: 'success', message: successMessage });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Workflow action failed.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleLoadAlternatives = async () => {
    if (!referral) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const alt = await getAlternativeCandidates(referral.id);
      setAlternatives(alt);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to load alternative hospital candidates.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmReroute = async () => {
    if (!referral || !rerouteCandidate || !rerouteReason.trim()) {
      return;
    }
    await runAction(
      () =>
        rerouteReferral(referral.id, {
          new_destination_hospital_id: rerouteCandidate.hospital.id,
          change_reason: rerouteReason.trim(),
          confirm_reroute: true,
          match_score: rerouteCandidate.match_score,
          match_rationale: {
            availability_tier: rerouteCandidate.availability_tier,
            ...rerouteCandidate.factor_breakdown,
          },
        }),
      `Referral rerouted to ${rerouteCandidate.hospital.name} (${rerouteCandidate.hospital.code}).`
    );
    setRerouteCandidate(null);
    setAlternatives(null);
    setRerouteReason('');
  };

  const handleCreateAppointment = async (e: FormEvent) => {
    e.preventDefault();
    if (!referral || !apptStart) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await createReferralAppointment(referral.id, {
        department_id: apptDeptId || null,
        scheduled_start: new Date(apptStart).toISOString(),
        scheduled_end: apptEnd ? new Date(apptEnd).toISOString() : null,
        location_details: apptLocation.trim() || null,
        attending_clinician: apptClinician.trim() || null,
        confirm_immediately: apptConfirm,
      });
      setApptLocation('');
      setApptClinician('');
      await loadDetail();
      setFeedback({ variant: 'success', message: 'Intake appointment recorded.' });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to save appointment.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleAppointmentStatus = async (appt: AppointmentItem, status: AppointmentItem['status']) => {
    if (!referral) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await updateReferralAppointment(referral.id, appt.id, { status });
      await loadDetail();
      setFeedback({ variant: 'success', message: `Appointment updated to ${status}.` });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to update appointment.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleCreateTransfer = async (e: FormEvent) => {
    e.preventDefault();
    if (!referral || !transportMode.trim()) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await createReferralTransfer(referral.id, {
        transport_mode: transportMode.trim(),
        escort_details: escortDetails.trim() || null,
      });
      await loadDetail();
      setFeedback({ variant: 'success', message: 'Transfer plan initiated cleanly.' });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to initiate transfer.'),
      });
    } finally {
      setBusy(false);
    }
  };

  const handleTransferProgress = async (transferId: string, nextStatus: TransferStatus) => {
    if (!referral) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await updateReferralTransfer(referral.id, transferId, {
        status: nextStatus,
        handover_notes: handoverNotes.trim() || undefined,
      });
      setHandoverNotes('');
      await loadDetail();
      setFeedback({ variant: 'success', message: `Transfer updated to ${nextStatus}.` });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Failed to update transfer status.'),
      });
    } finally {
      setBusy(false);
    }
  };

  if (loading && !referral) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-600 shadow-sm">
        <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" />
        <span>Loading referral coordination workspace...</span>
      </div>
    );
  }

  if (!referral) {
    return (
      <div className="space-y-4">
        {feedback && <FeedbackBanner variant={feedback.variant} message={feedback.message} />}
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-clinical-700">
          <ArrowLeft className="h-4 w-4" />
          Return to Dashboard
        </Link>
      </div>
    );
  }

  const activeHospitalIds = new Set(
    (user?.liaison_assignments ?? [])
      .filter((assignment) => assignment.is_active && (assignment.hospital?.is_active ?? true))
      .map((assignment) => assignment.hospital_id)
  );

  const isReferringSide = activeHospitalIds.has(referral.referring_hospital.id);
  const isReceivingSide = Boolean(
    referral.status !== 'REFERRAL_DRAFT' &&
      referral.current_receiving_hospital &&
      activeHospitalIds.has(referral.current_receiving_hospital.id)
  );
  const isSelfCreated = Boolean(user?.id && user.id === referral.created_by_user_id);
  const isSelfCreatedOnReceivingSide = isReceivingSide && isSelfCreated;
  const isTerminalReferral = referral.status === 'COMPLETED' || referral.status === 'CANCELLED';

  const navState = location.state as { fromScope?: 'REFERRING' | 'RECEIVING' } | null;
  const preferIncomingBack =
    navState?.fromScope === 'RECEIVING' ||
    (navState?.fromScope !== 'REFERRING' &&
      ((isReceivingSide && !isReferringSide) ||
        (!isReferringSide && !isReceivingSide && user?.role === 'RECEIVING_LIAISON')));
  const backRoute = preferIncomingBack ? '/receiving/referrals' : '/referring/referrals';
  const backLabel = preferIncomingBack ? 'Incoming Referrals' : 'Outgoing Referrals';
  const can = (action: string) => referral.allowed_next_actions.includes(action);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <Link
          to={backRoute}
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-clinical-700 hover:text-clinical-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to {backLabel}</span>
        </Link>
        <button
          type="button"
          onClick={() => void loadDetail()}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          <span>Refresh</span>
        </button>
      </div>

      {feedback && <FeedbackBanner variant={feedback.variant} message={feedback.message} />}

      {/* Header & Summary Card */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-100 pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="font-mono text-xl font-bold text-slate-900">{referral.referral_code}</h1>
              <ReferralStatusBadge status={referral.status} />
              <UrgencyBadge urgency={referral.urgency_level} />
            </div>
            <p className="mt-1 text-xs text-slate-500">
              {referral.patient_synthetic_ref} · Specialty:{' '}
              <span className="font-semibold text-slate-800">
                {referral.required_specialty_name ?? 'Unspecified'}
              </span>
            </p>
          </div>
          <div className="text-right text-xs text-slate-500">
            <p>Submitted: {referral.submitted_at ? new Date(referral.submitted_at).toLocaleString() : 'N/A'}</p>
            {referral.completed_at && (
              <p className="font-semibold text-emerald-700">
                Completed: {new Date(referral.completed_at).toLocaleString()}
              </p>
            )}
          </div>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
            <p className="font-semibold uppercase tracking-wider text-slate-500">Sending Facility</p>
            <p className="mt-1 text-sm font-semibold text-slate-900">{referral.referring_hospital.name}</p>
            <p className="font-mono text-slate-500">
              {referral.referring_hospital.code} · {referral.referring_hospital.city}
            </p>
          </div>
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
            <p className="font-semibold uppercase tracking-wider text-slate-500">Current Destination</p>
            {referral.current_receiving_hospital ? (
              <>
                <p className="mt-1 text-sm font-semibold text-slate-900">
                  {referral.current_receiving_hospital.name}
                </p>
                <p className="font-mono text-slate-500">
                  {referral.current_receiving_hospital.code} · {referral.current_receiving_hospital.city}
                </p>
              </>
            ) : (
              <p className="mt-1 text-slate-500">Pending destination selection</p>
            )}
          </div>
        </div>

        <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50/60 p-3.5 text-xs">
          <p className="font-semibold text-slate-800">Clinical Summary</p>
          <p className="mt-1 whitespace-pre-line leading-relaxed text-slate-700">
            {referral.clinical_summary}
          </p>
        </div>
      </section>

      {/* Documents Section (Phase 8) */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <FileText className="h-4 w-4 text-clinical-700" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-900">Attached A4 Referral Packets</h2>
        </div>
        {referral.documents.length === 0 ? (
          <p className="mt-2 text-xs text-slate-500">No PDF packets attached to this referral yet.</p>
        ) : (
          <div className="mt-3 space-y-2">
            {referral.documents.map((doc) => (
              <div
                key={doc.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-slate-900">{doc.title}</span>
                  <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[11px]">
                    v{doc.version}
                  </span>
                  {doc.is_current && (
                    <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                      Current
                    </span>
                  )}
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDownloadOrPreview(doc.id, referral.referral_code, doc.version, true)}
                    className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>Preview</span>
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDownloadOrPreview(doc.id, referral.referral_code, doc.version, false)}
                    className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-100"
                  >
                    <Download className="h-3.5 w-3.5" />
                    <span>Download PDF</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Self-review separation-of-duties notice for creators with receiving-side assignment */}
      {isSelfCreatedOnReceivingSide && !isTerminalReferral && (
        <div
          role="status"
          className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900 shadow-sm"
        >
          <span className="font-semibold">Self-review restriction:</span> because you created this
          referral, you cannot review it, accept or reject it, request additional information,
          manage receiving appointments, confirm arrival, or complete handover. Another authorized
          liaison at the receiving hospital must perform those receiving-side actions. Referring-side
          actions remain available if you are assigned to the referring hospital.
        </div>
      )}

      {/* Receiving Hospital Review Controls (Direction + Backend Authorized Actions) */}
      {!isSelfCreated &&
        (can('mark_under_review') || can('accept') || can('reject') || can('request_info')) && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Receiving Hospital Decision</h2>
          <p className="mt-1 text-xs text-slate-500">
            Acknowledge review, request clinical clarification, accept intake, or reject with a required reason.
          </p>

          <div className="mt-3 space-y-3">
            <textarea
              rows={2}
              value={decisionReason}
              onChange={(e) => setDecisionReason(e.target.value)}
              placeholder="Clinical rationale, acceptance notes, required clarification, or rejection reason..."
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none"
            />
            <div className="flex flex-wrap gap-2">
              {can('mark_under_review') && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void runAction(
                      () => markReferralUnderReview(referral.id),
                      'Referral marked as under clinical review.'
                    )
                  }
                  className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Mark Under Review
                </button>
              )}
              {can('accept') && !isSelfCreated && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void runAction(
                      () =>
                        recordReceivingDecision(referral.id, {
                          decision: 'ACCEPTED',
                          reason: decisionReason.trim() || undefined,
                        }),
                      'Referral accepted for intake coordination.'
                    )
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-800"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  <span>Accept Referral</span>
                </button>
              )}
              {can('request_info') && (
                <button
                  type="button"
                  disabled={busy || !decisionReason.trim()}
                  onClick={() =>
                    void runAction(
                      () =>
                        recordReceivingDecision(referral.id, {
                          decision: 'ADDITIONAL_INFO_REQUESTED',
                          reason: decisionReason.trim(),
                        }),
                      'Requested additional information from referring hospital.'
                    )
                  }
                  className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-50"
                >
                  Request Additional Info
                </button>
              )}
              {can('reject') && (
                <button
                  type="button"
                  disabled={busy || !decisionReason.trim()}
                  onClick={() => setConfirmRejectOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-rose-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-50"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  <span>Reject Referral</span>
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Referring Coordination Actions (Direction + Backend Authorized Actions) */}
      {(can('provide_info') || can('reroute') || can('cancel')) && (
        <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-slate-900">Referring Coordination Actions</h2>

          {can('provide_info') && (
            <div className="space-y-2 rounded-lg border border-amber-200 bg-amber-50/70 p-3.5">
              <p className="text-xs font-semibold text-amber-900">
                Receiving hospital requested clarification:
              </p>
              <textarea
                rows={2}
                value={clarificationNote}
                onChange={(e) => setClarificationNote(e.target.value)}
                placeholder="Provide requested clinical labs, vitals, or clarification..."
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
              />
              <button
                type="button"
                disabled={busy || clarificationNote.trim().length < 3}
                onClick={() =>
                  void runAction(
                    () => provideReferralInfo(referral.id, clarificationNote.trim()),
                    'Clarification submitted back to receiving hospital.'
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-50"
              >
                <Send className="h-3.5 w-3.5" />
                <span>Send Clarification</span>
              </button>
            </div>
          )}

          <div className="flex flex-wrap gap-2">
            {can('reroute') && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleLoadAlternatives()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-clinical-600/30 bg-clinical-50 px-3 py-1.5 text-xs font-semibold text-clinical-800 hover:bg-clinical-100"
              >
                <Building2 className="h-3.5 w-3.5" />
                <span>Find Alternative Hospitals</span>
              </button>
            )}
            {can('cancel') && (
              <button
                type="button"
                disabled={busy}
                onClick={() => setConfirmCancelOpen(true)}
                className="rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-50"
              >
                Cancel Referral
              </button>
            )}
          </div>

          {can('cancel') && (
            <input
              type="text"
              value={cancelReason}
              onChange={(e) => setCancelReason(e.target.value)}
              placeholder="Cancellation reason (required if cancelling referral)..."
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
          )}

          {alternatives && (
            <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold text-slate-900">
                    Phase 11 Alternative Destination Matching
                  </h3>
                  <p className="text-[11px] text-slate-600">
                    Reason: {alternatives.reason_for_alternative}
                  </p>
                </div>
              </div>
              <HospitalMatchingList
                matchResult={alternatives.matching}
                selectedHospitalId={rerouteCandidate?.hospital.id}
                actionLabel="Choose Alternative"
                onSelectHospital={(cand) => {
                  setRerouteCandidate(cand);
                  if (!rerouteReason) {
                    setRerouteReason(alternatives.reason_for_alternative);
                  }
                }}
              />
              {rerouteCandidate && (
                <div className="space-y-2 rounded-lg border border-clinical-600/30 bg-white p-3">
                  <label htmlFor="reroute-reason" className="block text-xs font-semibold text-slate-800">
                    Reason for Changing Destination to {rerouteCandidate.hospital.code} *
                  </label>
                  <input
                    id="reroute-reason"
                    value={rerouteReason}
                    onChange={(e) => setRerouteReason(e.target.value)}
                    placeholder="Document reason for rerouting..."
                    className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
                  />
                  <button
                    type="button"
                    disabled={busy || rerouteReason.trim().length < 3}
                    onClick={() => void handleConfirmReroute()}
                    className="rounded-lg bg-clinical-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-50"
                  >
                    Confirm Reroute to {rerouteCandidate.hospital.code}
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Appointments Section (Phase 12) */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <CalendarClock className="h-4 w-4 text-clinical-700" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-900">Appointments</h2>
        </div>

        {!isSelfCreated && can('manage_appointments') && (
          <form onSubmit={(e) => void handleCreateAppointment(e)} className="mt-3 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs sm:grid-cols-3">
            <div>
              <label htmlFor="appt-start" className="block font-medium text-slate-700">
                Start Date &amp; Time *
              </label>
              <input
                id="appt-start"
                type="datetime-local"
                required
                value={apptStart}
                onChange={(e) => setApptStart(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div>
              <label htmlFor="appt-end" className="block font-medium text-slate-700">
                End Date &amp; Time
              </label>
              <input
                id="appt-end"
                type="datetime-local"
                value={apptEnd}
                onChange={(e) => setApptEnd(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div>
              <label htmlFor="appt-dept" className="block font-medium text-slate-700">
                Receiving Department
              </label>
              <select
                id="appt-dept"
                value={apptDeptId}
                onChange={(e) => setApptDeptId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              >
                <option value="">General Intake</option>
                {departments.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="appt-loc" className="block font-medium text-slate-700">
                Ward / Location
              </label>
              <input
                id="appt-loc"
                value={apptLocation}
                onChange={(e) => setApptLocation(e.target.value)}
                placeholder="e.g. Cardiac ICU Ward B"
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div>
              <label htmlFor="appt-clin" className="block font-medium text-slate-700">
                Attending Clinician
              </label>
              <input
                id="appt-clin"
                value={apptClinician}
                onChange={(e) => setApptClinician(e.target.value)}
                placeholder="Clinician name"
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div className="flex items-end justify-between gap-2">
              <label className="inline-flex items-center gap-1.5 font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={apptConfirm}
                  onChange={(e) => setApptConfirm(e.target.checked)}
                />
                <span>Confirm now</span>
              </label>
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-clinical-700 px-3 py-1.5 font-semibold text-white hover:bg-clinical-800"
              >
                Schedule
              </button>
            </div>
          </form>
        )}

        <div className="mt-3 space-y-2">
          {referral.appointments.length === 0 ? (
            <p className="text-xs text-slate-500">No appointments scheduled yet.</p>
          ) : (
            referral.appointments.map((appt) => (
              <div
                key={appt.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs"
              >
                <div>
                  <p className="font-semibold text-slate-900">
                    {new Date(appt.scheduled_start).toLocaleString()} · {appt.hospital_code}
                    {appt.department_name ? ` (${appt.department_name})` : ''}
                  </p>
                  <p className="text-slate-600">
                    Status: <span className="font-semibold">{appt.status}</span>
                    {appt.location_details ? ` · Location: ${appt.location_details}` : ''}
                    {appt.attending_clinician ? ` · Clinician: ${appt.attending_clinician}` : ''}
                  </p>
                </div>
                {isReceivingSide &&
                  !isSelfCreated &&
                  can('manage_appointments') &&
                  appt.status !== 'COMPLETED' &&
                  appt.status !== 'CANCELLED' && (
                  <div className="flex gap-1.5">
                    {appt.status === 'SCHEDULED' && (
                      <button
                        type="button"
                        onClick={() => void handleAppointmentStatus(appt, 'CONFIRMED')}
                        className="rounded border border-emerald-300 bg-emerald-50 px-2 py-1 font-semibold text-emerald-800"
                      >
                        Confirm
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleAppointmentStatus(appt, 'COMPLETED')}
                      className="rounded border border-slate-300 bg-white px-2 py-1 font-semibold text-slate-700"
                    >
                      Mark Completed
                    </button>
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </section>

      {/* Transfers & Handover Section (Phase 12) */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex items-center gap-2">
          <Ambulance className="h-4 w-4 text-clinical-700" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-900">Patient Transfer &amp; Handover</h2>
        </div>

        {(can('coordinate_transfer') || can('update_transfer')) &&
          (referral.status === 'ACCEPTED' || referral.status === 'APPOINTMENT_CONFIRMED') && (
          <form onSubmit={(e) => void handleCreateTransfer(e)} className="mt-3 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs sm:grid-cols-3">
            <div>
              <label htmlFor="tr-mode" className="block font-medium text-slate-700">
                Transport Mode *
              </label>
              <input
                id="tr-mode"
                required
                value={transportMode}
                onChange={(e) => setTransportMode(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div>
              <label htmlFor="tr-escort" className="block font-medium text-slate-700">
                Clinical Escort
              </label>
              <input
                id="tr-escort"
                value={escortDetails}
                onChange={(e) => setEscortDetails(e.target.value)}
                placeholder="e.g. Critical care nurse + paramedic"
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1"
              />
            </div>
            <div className="flex items-end justify-end">
              <button
                type="submit"
                disabled={busy}
                className="rounded-lg bg-clinical-700 px-3.5 py-1.5 font-semibold text-white hover:bg-clinical-800"
              >
                Coordinate Transfer
              </button>
            </div>
          </form>
        )}

        <div className="mt-3 space-y-2">
          {referral.transfers.length === 0 ? (
            <p className="text-xs text-slate-500">No transfer plans created yet.</p>
          ) : (
            referral.transfers.map((tr) => (
              <div key={tr.id} className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-semibold text-slate-900">
                      {tr.from_hospital_code} → {tr.to_hospital_code} · Status: {tr.status}
                    </p>
                    <p className="text-slate-600">
                      Mode: {tr.transport_mode ?? 'Unspecified'}
                      {tr.escort_details ? ` · Escort: ${tr.escort_details}` : ''}
                    </p>
                    {tr.handover_notes && (
                      <p className="mt-1 text-slate-700">Handover Note: {tr.handover_notes}</p>
                    )}
                  </div>
                </div>
                {(can('coordinate_transfer') || can('update_transfer')) &&
                  tr.status !== 'HANDOVER_COMPLETE' &&
                  tr.status !== 'CANCELLED' && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <input
                      type="text"
                      value={handoverNotes}
                      onChange={(e) => setHandoverNotes(e.target.value)}
                      placeholder="Optional arrival or handover notes..."
                      className="flex-1 min-w-[200px] rounded border border-slate-300 bg-white px-2.5 py-1 text-xs"
                    />
                    {tr.status === 'PLANNED' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleTransferProgress(tr.id, 'DISPATCHED')}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 font-semibold text-slate-700"
                      >
                        Mark Dispatched
                      </button>
                    )}
                    {tr.status === 'DISPATCHED' && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleTransferProgress(tr.id, 'IN_TRANSIT')}
                        className="rounded border border-slate-300 bg-white px-2.5 py-1 font-semibold text-slate-700"
                      >
                        Mark In Transit
                      </button>
                    )}
                    {isReceivingSide &&
                      !isSelfCreated &&
                      can('update_transfer') &&
                      (tr.status === 'DISPATCHED' || tr.status === 'IN_TRANSIT') && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleTransferProgress(tr.id, 'ARRIVED')}
                        className="rounded border border-clinical-600/30 bg-clinical-50 px-2.5 py-1 font-semibold text-clinical-800"
                      >
                        Confirm Arrival
                      </button>
                    )}
                    {isReceivingSide &&
                      !isSelfCreated &&
                      can('update_transfer') &&
                      (tr.status === 'IN_TRANSIT' || tr.status === 'ARRIVED') && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleTransferProgress(tr.id, 'HANDOVER_COMPLETE')}
                        className="rounded bg-emerald-700 px-2.5 py-1 font-semibold text-white hover:bg-emerald-800"
                      >
                        Complete Handover
                      </button>
                    )}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </section>

      {/* Destination Attempts & Workflow Audit History (Phases 10-11) */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <Building2 className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">Destination Routing History</h2>
          </div>
          <div className="mt-3 space-y-2 text-xs">
            {referral.destination_attempts.map((att) => (
              <div key={att.id} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <div className="flex items-center justify-between font-semibold text-slate-900">
                  <span>
                    Attempt #{att.attempt_number}: {att.receiving_hospital_name} ({att.receiving_hospital_code})
                  </span>
                  <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[11px]">{att.status}</span>
                </div>
                {att.change_reason && (
                  <p className="mt-1 text-slate-600">Reason: {att.change_reason}</p>
                )}
              </div>
            ))}
          </div>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">Responses &amp; Audit Timeline</h2>
          </div>
          <div className="mt-3 space-y-2 text-xs">
            {referral.responses.map((resp) => (
              <div key={resp.id} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                <p className="font-semibold text-slate-900">
                  {resp.hospital_code} · {resp.decision} ({resp.responder_name})
                </p>
                {resp.reason && <p className="mt-1 text-slate-700">{resp.reason}</p>}
                <p className="mt-1 text-[11px] text-slate-400">
                  {new Date(resp.responded_at).toLocaleString()}
                </p>
              </div>
            ))}
            {referral.timeline.map((ev) => (
              <div key={ev.id} className="flex items-center justify-between rounded border border-slate-100 px-3 py-1.5">
                <span className="font-mono text-[11px] text-slate-700">{ev.action}</span>
                <span className="text-[11px] text-slate-400">
                  {new Date(ev.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </section>
      </div>

      {previewUrl && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4" role="dialog" aria-modal="true">
          <div className="flex h-[85vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
              <p className="text-sm font-semibold text-slate-900">Referral PDF Preview</p>
              <button
                type="button"
                onClick={() => {
                  URL.revokeObjectURL(previewUrl);
                  setPreviewUrl(null);
                }}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <iframe title="Referral PDF Preview" src={previewUrl} className="h-full w-full rounded-b-xl" />
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={confirmRejectOpen}
        title="Confirm Referral Rejection"
        description={`Reject referral ${referral.referral_code}? Reason: "${decisionReason.trim()}"`}
        confirmLabel="Confirm Rejection"
        variant="danger"
        loading={busy}
        onConfirm={() => {
          setConfirmRejectOpen(false);
          void runAction(
            () =>
              recordReceivingDecision(referral.id, {
                decision: 'REJECTED',
                reason: decisionReason.trim(),
              }),
            'Referral rejected and referring hospital notified.'
          );
        }}
        onCancel={() => setConfirmRejectOpen(false)}
      />

      <ConfirmDialog
        isOpen={confirmCancelOpen}
        title="Confirm Referral Cancellation"
        description="Withdraw this referral? Only cancel if the patient no longer requires coordination."
        confirmLabel="Confirm Cancel"
        variant="danger"
        loading={busy}
        onConfirm={() => {
          setConfirmCancelOpen(false);
          void runAction(
            () => cancelReferral(referral.id, cancelReason.trim() || 'Withdrawn by referring liaison'),
            'Referral cancelled cleanly.'
          );
        }}
        onCancel={() => setConfirmCancelOpen(false)}
      />
    </div>
  );
}
