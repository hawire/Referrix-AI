import { Link } from 'react-router-dom';
import { FileText, RefreshCw } from 'lucide-react';
import type { DraftExtractionStatus, ReferralDraftSummary } from '../../types/extraction';
import { DraftStatusBadge } from './FieldStatusBadge';

interface SavedDraftsPanelProps {
  drafts: ReferralDraftSummary[];
  loading: boolean;
  statusFilter: DraftExtractionStatus | '';
  onStatusFilterChange: (next: DraftExtractionStatus | '') => void;
  onRefresh: () => void;
  onOpenDraft: (draft: ReferralDraftSummary) => void;
}

export function SavedDraftsPanel({
  drafts,
  loading,
  statusFilter,
  onStatusFilterChange,
  onRefresh,
  onOpenDraft,
}: SavedDraftsPanelProps) {
  return (
    <section
      aria-label="Saved referral drafts"
      className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Saved Referral Drafts</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Reopen extracted patient referral drafts scoped strictly to your authorized facility.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <label htmlFor="draft-status-filter" className="sr-only">
            Filter drafts by extraction status
          </label>
          <select
            id="draft-status-filter"
            value={statusFilter}
            onChange={(e) => onStatusFilterChange(e.target.value as DraftExtractionStatus | '')}
            className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
          >
            <option value="">All Draft Statuses</option>
            <option value="EXTRACTED">Extracted</option>
            <option value="NEEDS_VERIFICATION">Needs Review</option>
            <option value="HAS_CONFLICTS">Has Conflicts</option>
            <option value="HUMAN_VERIFIED">Human Verified</option>
          </select>

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {loading && drafts.length === 0 ? (
        <p className="mt-4 rounded-lg border border-dashed border-slate-200 p-6 text-center text-xs text-slate-500">
          Loading saved referral drafts...
        </p>
      ) : drafts.length === 0 ? (
        <div className="mt-4 rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-6 text-center text-xs text-slate-600">
          No referral drafts match the current filter. Select a conversation and click
          {' '}&ldquo;Extract Referral Information&rdquo; to create a structured draft.
        </div>
      ) : (
        <ul className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
          {drafts.map((draft) => (
            <li
              key={draft.id}
              className="flex flex-col justify-between rounded-lg border border-slate-200 bg-slate-50/50 p-4"
            >
              <div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <DraftStatusBadge status={draft.extraction_status} />
                    {draft.conversation_id === null && (
                      <span className="rounded bg-slate-200 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                        Manual Draft
                      </span>
                    )}
                  </div>
                  {draft.urgency_level && (
                    <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                      {draft.urgency_level}
                    </span>
                  )}
                </div>

                <p className="mt-2 text-sm font-semibold text-slate-900">
                  {draft.chief_complaint ?? 'Untitled Referral Draft'}
                </p>
                <p className="mt-1 text-xs text-slate-600">
                  {draft.patient_age_group_or_age ? `${draft.patient_age_group_or_age}` : 'Age unstated'}
                  {draft.patient_sex ? ` · ${draft.patient_sex}` : ''}
                  {draft.required_specialty_name ? ` · ${draft.required_specialty_name}` : ''}
                </p>
                <p className="mt-1 text-[11px] text-slate-500">
                  Extracted: {draft.extracted_fields_count} · Missing: {draft.missing_fields_count} ·
                  Conflicts: {draft.conflicting_fields_count}
                </p>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => onOpenDraft(draft)}
                  className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-clinical-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800"
                >
                  <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Open Draft</span>
                </button>
                <Link
                  to={`/referring/create?draftId=${draft.id}`}
                  className="inline-flex items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                >
                  Edit in Form
                </Link>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
