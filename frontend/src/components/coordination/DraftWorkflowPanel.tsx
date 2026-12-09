import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  AlertTriangle,
  Building2,
  Download,
  Eye,
  FileText,
  RefreshCw,
  Send,
  X,
} from 'lucide-react';
import {
  downloadDocumentBlob,
  generateDraftDocument,
  listDraftDocuments,
  matchHospitalsForReferral,
  selectDraftDestination,
  submitReferral,
} from '../../api/coordination';
import { extractApiErrorMessage } from '../../api/errors';
import type {
  HospitalMatchCandidate,
  HospitalMatchResponse,
  ReferralDocumentList,
} from '../../types/coordination';
import type { ReferralDraftDetail } from '../../types/extraction';
import { ConfirmDialog } from '../common/ConfirmDialog';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { HospitalMatchingList } from './HospitalMatchingList';

interface DraftWorkflowPanelProps {
  draft: ReferralDraftDetail;
  onDraftUpdated: (draft: ReferralDraftDetail) => void;
}

export function DraftWorkflowPanel({ draft, onDraftUpdated }: DraftWorkflowPanelProps) {
  const navigate = useNavigate();
  const [docList, setDocList] = useState<ReferralDocumentList | null>(null);
  const [generatingPdf, setGeneratingPdf] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const [matchResult, setMatchResult] = useState<HospitalMatchResponse | null>(null);
  const [matchingLoading, setMatchingLoading] = useState(false);
  const [selectingHospitalId, setSelectingHospitalId] = useState<string | null>(null);
  const [selectedCandidate, setSelectedCandidate] = useState<HospitalMatchCandidate | null>(null);

  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submissionNotes, setSubmissionNotes] = useState('');
  const [feedback, setFeedback] = useState<{ variant: 'success' | 'error'; message: string } | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const res = await listDraftDocuments(draft.id);
        if (active && res && Array.isArray(res.items)) {
          setDocList(res);
        }
      } catch {
        // Ignore silent background load error if draft has no documents endpoint mocked yet
      }
    })();
    return () => {
      active = false;
    };
  }, [draft.id, draft.updated_at]);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const currentDoc = docList?.items.find((d) => d.is_current) ?? null;

  const handleGeneratePdf = async () => {
    setGeneratingPdf(true);
    setFeedback(null);
    try {
      await generateDraftDocument(draft.id);
      const updated = await listDraftDocuments(draft.id);
      setDocList(updated);
      setFeedback({
        variant: 'success',
        message: 'A4 referral PDF packet generated cleanly in private storage.',
      });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Failed to generate referral PDF document.'),
      });
    } finally {
      setGeneratingPdf(false);
    }
  };

  const handlePreviewOrDownload = async (inline: boolean) => {
    if (!currentDoc) {
      return;
    }
    setDownloadingPdf(true);
    setFeedback(null);
    try {
      const blob = await downloadDocumentBlob(currentDoc.id, inline);
      if (inline) {
        if (previewUrl) {
          URL.revokeObjectURL(previewUrl);
        }
        setPreviewUrl(URL.createObjectURL(blob));
      } else {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `referrix-referral-${currentDoc.reference_number}-v${currentDoc.version}.pdf`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
      }
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to load authorized PDF packet.'),
      });
    } finally {
      setDownloadingPdf(false);
    }
  };

  const handleRunMatching = async () => {
    setMatchingLoading(true);
    setFeedback(null);
    try {
      const res = await matchHospitalsForReferral({
        draft_id: draft.id,
        include_unsuitable: true,
      });
      setMatchResult(res);
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to run hospital resource matching.'),
      });
    } finally {
      setMatchingLoading(false);
    }
  };

  const handleSelectHospital = async (cand: HospitalMatchCandidate) => {
    setSelectingHospitalId(cand.hospital.id);
    setFeedback(null);
    try {
      await selectDraftDestination(draft.id, cand.hospital.id);
      setSelectedCandidate(cand);
      onDraftUpdated({
        ...draft,
        destination_hospital_id: cand.hospital.id,
      });
      const updatedDocs = await listDraftDocuments(draft.id).catch(() => null);
      if (updatedDocs) {
        setDocList(updatedDocs);
      }
      setFeedback({
        variant: 'success',
        message: `Destination hospital selected: ${cand.hospital.name} (${cand.hospital.code}).`,
      });
    } catch (err) {
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Unable to select destination hospital.'),
      });
    } finally {
      setSelectingHospitalId(null);
    }
  };

  const handleConfirmSubmit = async () => {
    if (!draft.destination_hospital_id) {
      return;
    }
    setSubmitting(true);
    setFeedback(null);
    try {
      const created = await submitReferral({
        draft_id: draft.id,
        destination_hospital_id: draft.destination_hospital_id,
        confirm_information: true,
        match_score: selectedCandidate?.match_score,
        match_rationale: selectedCandidate
          ? {
              availability_tier: selectedCandidate.availability_tier,
              ...selectedCandidate.factor_breakdown,
            }
          : undefined,
        submission_notes: submissionNotes.trim() || undefined,
      });
      setConfirmSubmitOpen(false);
      navigate(`/referrals/${created.id}`);
    } catch (err) {
      setConfirmSubmitOpen(false);
      setFeedback({
        variant: 'error',
        message: extractApiErrorMessage(err, 'Referral submission failed.'),
      });
    } finally {
      setSubmitting(false);
    }
  };

  const hasUnresolvedConflicts = draft.summary.conflicting_fields_count > 0;
  const canSubmit = Boolean(draft.destination_hospital_id) && !hasUnresolvedConflicts;

  return (
    <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">
            Phases 8–10: PDF Packet, Hospital Matching &amp; Submission
          </h3>
          <p className="text-xs text-slate-500">
            Generate an official A4 packet, compare verified hospital capacity, and submit under human confirmation.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={generatingPdf}
            onClick={() => void handleGeneratePdf()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {generatingPdf ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <FileText className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
            )}
            <span>{currentDoc ? 'Regenerate PDF' : 'Generate A4 PDF'}</span>
          </button>

          <button
            type="button"
            disabled={matchingLoading}
            onClick={() => void handleRunMatching()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-clinical-600/30 bg-clinical-50 px-3 py-1.5 text-xs font-semibold text-clinical-800 hover:bg-clinical-100 disabled:opacity-60"
          >
            <Building2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{matchingLoading ? 'Matching Hospitals...' : 'Match Hospitals'}</span>
          </button>

          <button
            type="button"
            disabled={!canSubmit || submitting}
            onClick={() => setConfirmSubmitOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Confirm &amp; Submit Referral</span>
          </button>
        </div>
      </div>

      {feedback && <FeedbackBanner variant={feedback.variant} message={feedback.message} />}

      {currentDoc && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-4 w-4 text-clinical-700" aria-hidden="true" />
            <span className="font-semibold text-slate-900">{currentDoc.title}</span>
            <span className="rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[11px] text-slate-800">
              v{currentDoc.version}
            </span>
            {currentDoc.is_outdated && (
              <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                <AlertTriangle className="h-3 w-3" aria-hidden="true" />
                Outdated — draft updated
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={downloadingPdf}
              onClick={() => void handlePreviewOrDownload(true)}
              className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <Eye className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Preview PDF</span>
            </button>
            <button
              type="button"
              disabled={downloadingPdf}
              onClick={() => void handlePreviewOrDownload(false)}
              className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Download PDF</span>
            </button>
          </div>
        </div>
      )}

      {!draft.destination_hospital_id && (
        <p className="text-xs text-amber-800">
          Run <strong>Match Hospitals</strong> and select a receiving hospital before submitting this referral.
        </p>
      )}

      {hasUnresolvedConflicts && (
        <p className="text-xs text-rose-700">
          Resolve all conflicting extracted fields before submitting this referral.
        </p>
      )}

      {canSubmit && (
        <div>
          <label htmlFor="submission-notes" className="block text-xs font-medium text-slate-700">
            Submission Handover Note (Optional)
          </label>
          <textarea
            id="submission-notes"
            rows={2}
            value={submissionNotes}
            onChange={(e) => setSubmissionNotes(e.target.value)}
            placeholder="Optional operational instructions for the receiving liaison..."
            className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-clinical-600 focus:outline-none"
          />
        </div>
      )}

      {matchResult && (
        <HospitalMatchingList
          matchResult={matchResult}
          selectedHospitalId={draft.destination_hospital_id}
          selectingHospitalId={selectingHospitalId}
          onSelectHospital={(cand) => void handleSelectHospital(cand)}
        />
      )}

      {previewUrl && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Referral PDF Packet Preview"
        >
          <div className="flex h-[85vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
              <p className="text-sm font-semibold text-slate-900">A4 Referral Packet Preview</p>
              <button
                type="button"
                onClick={() => {
                  URL.revokeObjectURL(previewUrl);
                  setPreviewUrl(null);
                }}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
                aria-label="Close preview"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <iframe title="Referral PDF Preview" src={previewUrl} className="h-full w-full rounded-b-xl" />
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={confirmSubmitOpen}
        title="Confirm & Submit Patient Referral"
        description="Confirm that extracted/corrected clinical fields, selected destination hospital, and referral packet are accurate for institutional submission."
        confirmLabel="Submit Referral"
        variant="primary"
        loading={submitting}
        onConfirm={() => void handleConfirmSubmit()}
        onCancel={() => setConfirmSubmitOpen(false)}
      />
    </section>
  );
}
