import { Archive, Building2, Database, MessageSquarePlus } from 'lucide-react';
import type { LiaisonAssignment } from '../../types/auth';
import type { ConversationSummary } from '../../types/ai';

interface AIConversationSidebarProps {
  conversations: ConversationSummary[];
  selectedConversationId: string | null;
  selectedHospitalId: string | undefined;
  activeAssignments: LiaisonAssignment[];
  includeArchived: boolean;
  loadingList: boolean;
  creating: boolean;
  hasMore: boolean;
  onSelectHospital: (hospitalId: string) => void;
  onSelectConversation: (conversationId: string) => void;
  onCreateConversation: () => void;
  onToggleIncludeArchived: (next: boolean) => void;
  onLoadMore: () => void;
}

export function AIConversationSidebar({
  conversations,
  selectedConversationId,
  selectedHospitalId,
  activeAssignments,
  includeArchived,
  loadingList,
  creating,
  hasMore,
  onSelectHospital,
  onSelectConversation,
  onCreateConversation,
  onToggleIncludeArchived,
  onLoadMore,
}: AIConversationSidebarProps) {
  return (
    <aside
      aria-label="Conversation history sidebar"
      className="flex h-full flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
    >
      <div className="space-y-3">
        <button
          type="button"
          onClick={onCreateConversation}
          disabled={creating || !selectedHospitalId}
          className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-clinical-700 px-3.5 py-2.5 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-clinical-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          <MessageSquarePlus className="h-4 w-4" aria-hidden="true" />
          <span>{creating ? 'Starting...' : 'New Conversation'}</span>
        </button>

        {activeAssignments.length > 1 && (
          <div>
            <label
              htmlFor="ai-hospital-selector"
              className="block text-xs font-medium text-slate-600"
            >
              Active Hospital Scope
            </label>
            <div className="relative mt-1">
              <select
                id="ai-hospital-selector"
                value={selectedHospitalId ?? ''}
                onChange={(e) => onSelectHospital(e.target.value)}
                disabled={loadingList}
                className="block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20 disabled:opacity-60"
              >
                {activeAssignments.map((assignment) => (
                  <option key={assignment.id} value={assignment.hospital_id}>
                    {assignment.hospital?.code ?? 'HOSP'} —{' '}
                    {assignment.hospital?.name ?? assignment.hospital_id}
                    {assignment.is_primary ? ' (Primary)' : ''}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        <label className="flex cursor-pointer items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
          <span className="flex items-center gap-1.5 font-medium">
            <Archive className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
            Show archived threads
          </span>
          <input
            type="checkbox"
            checked={includeArchived}
            onChange={(e) => onToggleIncludeArchived(e.target.checked)}
            className="h-3.5 w-3.5 rounded border-slate-300 text-clinical-700 focus:ring-clinical-600"
          />
        </label>
      </div>

      <div className="mt-4 flex-1 overflow-y-auto pr-0.5">
        <p className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Previous Conversations ({conversations.length})
        </p>

        {loadingList && conversations.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 p-4 text-center text-xs text-slate-500">
            Loading conversations...
          </p>
        ) : conversations.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/70 p-4 text-center text-xs text-slate-600">
            No conversations yet for this hospital scope.
          </div>
        ) : (
          <ul className="space-y-1.5">
            {conversations.map((conv) => {
              const isSelected = conv.id === selectedConversationId;
              return (
                <li key={conv.id}>
                  <button
                    type="button"
                    onClick={() => onSelectConversation(conv.id)}
                    aria-current={isSelected ? 'true' : undefined}
                    className={`w-full rounded-lg border px-3 py-2.5 text-left transition-colors ${
                      isSelected
                        ? 'border-clinical-600 bg-clinical-50/70 ring-1 ring-clinical-600/20'
                        : 'border-slate-200 bg-white hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="line-clamp-2 text-xs font-semibold text-slate-900">
                        {conv.title}
                      </p>
                      {conv.status === 'ARCHIVED' && (
                        <span className="shrink-0 rounded-full bg-slate-200 px-1.5 py-0.5 text-[10px] font-medium text-slate-700">
                          Archived
                        </span>
                      )}
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      {conv.hospital && (
                        <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                          <Building2 className="h-2.5 w-2.5" aria-hidden="true" />
                          {conv.hospital.code}
                        </span>
                      )}
                      <span>{conv.message_count} msgs</span>
                      {conv.has_memory_summary && (
                        <span
                          className="inline-flex items-center gap-0.5 rounded bg-sky-50 px-1.5 py-0.5 text-[10px] font-medium text-sky-700"
                          title="Conversation context summary persisted"
                        >
                          <Database className="h-2.5 w-2.5" aria-hidden="true" />
                          Memory
                        </span>
                      )}
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>
        )}

        {hasMore && (
          <button
            type="button"
            onClick={onLoadMore}
            disabled={loadingList}
            className="mt-3 w-full rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            {loadingList ? 'Loading...' : 'Load Older Conversations'}
          </button>
        )}
      </div>
    </aside>
  );
}
