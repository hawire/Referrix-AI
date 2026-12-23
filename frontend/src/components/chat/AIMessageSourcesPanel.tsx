import { useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ChevronDown,
  ChevronRight,
  Database,
  FileEdit,
  FileText,
  Hospital,
  Info,
  SearchX,
  XCircle,
} from 'lucide-react';
import type { AISourceCategory, AISourceItem, ConversationMessage } from '../../types/ai';
import { VerificationStatusBadge } from './VerificationStatusBadge';

const CATEGORY_META: Record<
  AISourceCategory,
  { label: string; badgeClass: string; icon: typeof FileText }
> = {
  referral: {
    label: 'Referral',
    badgeClass: 'bg-clinical-50 text-clinical-800 border-clinical-200',
    icon: FileText,
  },
  hospital: {
    label: 'Hospital',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200',
    icon: Building2,
  },
  hospital_resource: {
    label: 'Hospital Resource',
    badgeClass: 'bg-teal-50 text-teal-800 border-teal-200',
    icon: Hospital,
  },
  notification: {
    label: 'Notification',
    badgeClass: 'bg-indigo-50 text-indigo-800 border-indigo-200',
    icon: Bell,
  },
  dashboard_summary: {
    label: 'Dashboard Summary',
    badgeClass: 'bg-slate-100 text-slate-800 border-slate-200',
    icon: BarChart3,
  },
  draft: {
    label: 'Draft',
    badgeClass: 'bg-amber-50 text-amber-800 border-amber-200',
    icon: FileEdit,
  },
};

const METADATA_LABELS: Record<string, string> = {
  direction: 'Direction',
  status: 'Status',
  urgency_level: 'Urgency',
  required_specialty: 'Specialty',
  referring_hospital: 'Referring Hospital',
  receiving_hospital: 'Receiving Hospital',
  attempts_count: 'Destination Attempts',
  responses_count: 'Hospital Responses',
  appointments_count: 'Appointments',
  transfers_count: 'Transfers',
  submitted_at: 'Submitted',
  updated_at: 'Last Updated',
  verified_at: 'Verified At',
  created_at: 'Created At',
  resource_type: 'Resource Type',
  availability_status: 'Availability',
  capacity: 'Capacity',
  department: 'Department',
  specialty: 'Specialty',
  city: 'City',
  region: 'Region',
  facility_level: 'Facility Level',
  assigned_to_user: 'Your Assigned Hospital',
  department_count: 'Active Departments',
  specialties: 'Specialties',
  extraction_status: 'Extraction Status',
  is_validated: 'Validated',
  missing_fields_count: 'Missing Fields',
  conflicting_fields_count: 'Conflicting Fields',
  notification_type: 'Notification Type',
  hospital_code: 'Hospital',
  referral_id: 'Referral ID',
  is_read: 'Read',
  scope: 'Scope',
  referring_total: 'Outgoing Referrals',
  referring_pending: 'Outgoing Pending',
  referring_accepted: 'Outgoing Accepted',
  receiving_total: 'Incoming Referrals',
  receiving_pending: 'Incoming Pending',
  receiving_accepted: 'Incoming Accepted',
};

function formatMetaValue(val: string | number | boolean | null): string {
  if (typeof val === 'boolean') {
    return val ? 'Yes' : 'No';
  }
  return String(val ?? '');
}

function SourceRow({ source }: { source: AISourceItem }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const cat = CATEGORY_META[source.category] ?? CATEGORY_META.dashboard_summary;
  const Icon = cat.icon;
  const metaEntries = Object.entries(source.metadata || {}).filter(
    ([, val]) => val !== null && val !== undefined && val !== ''
  );
  const hasInspectableDetails =
    Boolean(source.freshness_note) ||
    Boolean(source.hospital_name) ||
    Boolean(source.record_id) ||
    metaEntries.length > 0;

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${cat.badgeClass}`}
            >
              <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
              <span>{cat.label}</span>
            </span>
            {source.hospital_code && (
              <span className="rounded bg-slate-200/80 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-slate-700">
                {source.hospital_code}
              </span>
            )}
            {source.record_code && source.record_code !== source.hospital_code && (
              <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-slate-600 ring-1 ring-slate-200">
                {source.record_code}
              </span>
            )}
            {source.verification_status && (
              <VerificationStatusBadge status={source.verification_status} />
            )}
          </div>
          <p className="font-medium text-slate-900">{source.title}</p>
        </div>

        {hasInspectableDetails && (
          <button
            type="button"
            onClick={() => setDetailsOpen((prev) => !prev)}
            aria-expanded={detailsOpen}
            className="inline-flex items-center gap-1 rounded border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            {detailsOpen ? (
              <ChevronDown className="h-3 w-3" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-3 w-3" aria-hidden="true" />
            )}
            <span>{detailsOpen ? 'Hide details' : 'Details'}</span>
          </button>
        )}
      </div>

      {detailsOpen && (
        <div className="mt-2 space-y-1.5 border-t border-slate-200 pt-2 text-[11px] text-slate-600">
          {source.verification_status && (
            <div>
              <VerificationStatusBadge status={source.verification_status} showHint />
            </div>
          )}
          {source.freshness_note && (
            <p className="rounded bg-white px-2 py-1 text-slate-700 ring-1 ring-slate-200">
              {source.freshness_note}
            </p>
          )}
          <dl className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-2">
            {source.hospital_name && (
              <div className="flex items-baseline gap-1.5">
                <dt className="font-semibold text-slate-700">Hospital:</dt>
                <dd className="truncate text-slate-600">{source.hospital_name}</dd>
              </div>
            )}
            {source.record_id && (
              <div className="flex items-baseline gap-1.5">
                <dt className="font-semibold text-slate-700">Record ID:</dt>
                <dd className="truncate font-mono text-[10px] text-slate-600">{source.record_id}</dd>
              </div>
            )}
            {metaEntries.map(([key, val]) => (
              <div key={key} className="flex items-baseline gap-1.5">
                <dt className="font-semibold text-slate-700">
                  {METADATA_LABELS[key] ?? key}:
                </dt>
                <dd className="truncate text-slate-600">{formatMetaValue(val)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </div>
  );
}

export function AIMessageSourcesPanel({ message }: { message: ConversationMessage }) {
  const [expanded, setExpanded] = useState(false);
  const sources = message.sources ?? [];
  const meta = message.retrieval_metadata ?? null;

  if (!meta && sources.length === 0) {
    return null;
  }

  if (meta?.retrieval_status === 'not_used' && sources.length === 0) {
    return (
      <div className="mt-2.5 flex items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
        <Info className="h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
        <span>Answered without database retrieval.</span>
      </div>
    );
  }

  if (meta?.retrieval_status === 'failed') {
    return (
      <div
        role="alert"
        className="mt-2.5 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-900"
      >
        <div className="flex items-start gap-2">
          <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-700" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold">
              Database retrieval failed — requested records could not be retrieved.
            </p>
            {meta.failed_tools.length > 0 && (
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-rose-800">
                {meta.failed_tools.map((ft, idx) => (
                  <li key={`${ft.tool_name}-${idx}`}>
                    <span className="font-medium">{ft.label}:</span>{' '}
                    {ft.message ?? 'Retrieval did not succeed.'}
                  </li>
                ))}
              </ul>
            )}
            <p className="text-[11px] text-rose-800">
              Do not treat this failure as an empty search result. Retry or verify records directly.
            </p>
          </div>
        </div>
      </div>
    );
  }

  if (meta?.retrieval_status === 'empty' && sources.length === 0) {
    return (
      <div
        role="status"
        className="mt-2.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700"
      >
        <div className="flex items-start gap-2">
          <SearchX className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold text-slate-800">
              Database checked · No matching records found
            </p>
            {meta.empty_tools.length > 0 && (
              <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-slate-600">
                {meta.empty_tools.map((et, idx) => (
                  <li key={`${et.tool_name}-${idx}`}>
                    <span className="font-medium">{et.label}:</span>{' '}
                    {et.message ?? 'No matching authorized records found.'}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    );
  }

  const isPartial = meta?.retrieval_status === 'partial_failure';
  const hasNonVerified = Boolean(meta?.has_unverified_or_stale_resources);

  return (
    <div className="mt-2.5 space-y-2">
      {isPartial && meta && (
        <div
          role="alert"
          className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950"
        >
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
            <div className="space-y-1">
              <p className="font-semibold">
                Partial retrieval failure: {meta.failed_tool_count} lookup(s) failed while{' '}
                {meta.succeeded_tool_count} succeeded.
              </p>
              {meta.failed_tools.length > 0 && (
                <ul className="list-disc space-y-0.5 pl-4 text-[11px] text-amber-900">
                  {meta.failed_tools.map((ft, idx) => (
                    <li key={`${ft.tool_name}-${idx}`}>
                      <span className="font-medium">{ft.label}:</span>{' '}
                      {ft.message ?? 'Could not retrieve requested records.'}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      )}

      {sources.length > 0 && (
        <div className="rounded-lg border border-slate-200 bg-white">
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
            className="flex w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-left text-xs font-semibold text-slate-800 hover:bg-slate-50"
          >
            <span className="inline-flex items-center gap-1.5">
              <Database className="h-3.5 w-3.5 text-clinical-700" aria-hidden="true" />
              <span>Database Sources ({sources.length})</span>
              {hasNonVerified && (
                <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-900">
                  Includes unverified / stale / demo resources
                </span>
              )}
            </span>
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-clinical-700">
              <span>{expanded ? 'Hide sources' : 'View sources'}</span>
              {expanded ? (
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              )}
            </span>
          </button>

          {expanded && (
            <div className="space-y-2 border-t border-slate-200 px-3 py-2.5">
              {hasNonVerified && (
                <p className="rounded border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
                  One or more retrieved resources are Stale, Unverified, Demo Only, or Unknown.
                  Confirm current capacity directly before initiating transfer.
                </p>
              )}

              <div className="space-y-2">
                {sources.map((src) => (
                  <SourceRow key={src.source_id} source={src} />
                ))}
              </div>

              {meta?.truncated_sources && (
                <p className="text-[11px] text-slate-500">
                  Showing {sources.length} of {meta.total_sources} retrieved source records.
                </p>
              )}

              {meta && meta.empty_tools.length > 0 && (
                <div className="rounded border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-600">
                  <span className="font-semibold">Other checked scopes with 0 matches:</span>{' '}
                  {meta.empty_tools.map((et) => et.label).join(', ')}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
