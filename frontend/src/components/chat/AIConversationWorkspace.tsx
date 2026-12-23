import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Archive,
  BotMessageSquare,
  Check,
  Database,
  FileSearch,
  FolderOpen,
  History,
  MessageSquare,
  PanelLeft,
  Pencil,
  RefreshCw,
  Send,
  ShieldCheck,
  X,
} from 'lucide-react';
import {
  archiveConversation,
  createConversation,
  fetchConversationDetail,
  fetchConversations,
  renameConversation,
  sendConversationMessage,
} from '../../api/ai';
import {
  extractConversationReferral,
  fetchReferralDraftDetail,
  fetchReferralDrafts,
} from '../../api/extraction';
import { extractApiErrorMessage } from '../../api/errors';
import type { HospitalSummary, LiaisonAssignment } from '../../types/auth';
import type {
  AIProviderStatus,
  ConversationMemory,
  ConversationMessage,
  ConversationSummary,
} from '../../types/ai';
import type {
  DraftExtractionStatus,
  ReferralDraftDetail,
  ReferralDraftSummary,
} from '../../types/extraction';
import { ConfirmDialog } from '../common/ConfirmDialog';
import { FeedbackBanner } from '../common/FeedbackBanner';
import { ReferralDraftPanel } from '../extraction/ReferralDraftPanel';
import { SavedDraftsPanel } from '../extraction/SavedDraftsPanel';
import { AIConversationSidebar } from './AIConversationSidebar';
import { AIMessageBubble } from './AIMessageBubble';

interface AIConversationWorkspaceProps {
  mode: 'referring' | 'receiving';
}

export function AIConversationWorkspace({ mode }: AIConversationWorkspaceProps) {
  const isReferring = mode === 'referring';

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [totalConversations, setTotalConversations] = useState(0);
  const [hasMoreConversations, setHasMoreConversations] = useState(false);
  const [selectedHospital, setSelectedHospital] = useState<HospitalSummary | null>(null);
  const [selectedHospitalId, setSelectedHospitalId] = useState<string | undefined>(undefined);
  const [activeAssignments, setActiveAssignments] = useState<LiaisonAssignment[]>([]);
  const [aiStatus, setAiStatus] = useState<AIProviderStatus | null>(null);
  const [includeArchived, setIncludeArchived] = useState(false);

  const [selectedConversationId, setSelectedConversationId] = useState<string | null>(null);
  const [activeConversation, setActiveConversation] = useState<ConversationSummary | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [messagesTotal, setMessagesTotal] = useState(0);
  const [messagesHasMore, setMessagesHasMore] = useState(false);
  const [memory, setMemory] = useState<ConversationMemory | null>(null);
  const [showMemorySummary, setShowMemorySummary] = useState(false);

  const [loadingList, setLoadingList] = useState(true);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [creating, setCreating] = useState(false);
  const [sending, setSending] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [confirmArchiveOpen, setConfirmArchiveOpen] = useState(false);

  const [isRenaming, setIsRenaming] = useState(false);
  const [renameDraft, setRenameDraft] = useState('');
  const [savingRename, setSavingRename] = useState(false);

  const [draftMessage, setDraftMessage] = useState('');
  const [failedPrompt, setFailedPrompt] = useState<string | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const [activeView, setActiveView] = useState<'chat' | 'draft' | 'saved_drafts'>('chat');
  const [currentDraft, setCurrentDraft] = useState<ReferralDraftDetail | null>(null);
  const [extracting, setExtracting] = useState(false);
  const [extractionError, setExtractionError] = useState<string | null>(null);
  const [savedDrafts, setSavedDrafts] = useState<ReferralDraftSummary[]>([]);
  const [loadingDrafts, setLoadingDrafts] = useState(false);
  const [draftStatusFilter, setDraftStatusFilter] = useState<DraftExtractionStatus | ''>('');

  const listSeqRef = useRef(0);
  const detailSeqRef = useRef(0);
  const messagesEndRef = useRef<HTMLDivElement | null>(null);
  const selectedConversationRef = useRef<string | null>(null);

  useEffect(() => {
    selectedConversationRef.current = selectedConversationId;
  }, [selectedConversationId]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView?.({ behavior: 'smooth' });
  }, [messages.length, sending, selectedConversationId]);

  const loadConversationDetail = useCallback(async (conversationId: string) => {
    const seq = ++detailSeqRef.current;
    setLoadingDetail(true);
    setSendError(null);
    setFailedPrompt(null);
    setExtractionError(null);
    setCurrentDraft(null);
    try {
      const detail = await fetchConversationDetail(conversationId, { limit: 50, offset: 0 });
      if (seq !== detailSeqRef.current) {
        return;
      }
      setActiveConversation(detail.conversation);
      setMessages(detail.messages);
      setMessagesTotal(detail.messages_total);
      setMessagesHasMore(detail.messages_has_more);
      setMemory(detail.memory);
      setAiStatus(detail.ai_status);
      setIsRenaming(false);
      if (isReferring && detail.conversation.referral_draft_id) {
        try {
          const loadedDraft = await fetchReferralDraftDetail(detail.conversation.referral_draft_id);
          if (seq === detailSeqRef.current) {
            setCurrentDraft(loadedDraft);
          }
        } catch {
          // Non-blocking preload failure surfaced when explicitly opening or extracting
        }
      }
    } catch (err) {
      if (seq === detailSeqRef.current) {
        setWorkspaceError(extractApiErrorMessage(err, 'Unable to load conversation transcript.'));
      }
    } finally {
      if (seq === detailSeqRef.current) {
        setLoadingDetail(false);
      }
    }
  }, [isReferring]);

  const loadConversations = useCallback(
    async (options?: {
      hospitalId?: string;
      includeArchivedOverride?: boolean;
      preferredConversationId?: string | null;
    }) => {
      const seq = ++listSeqRef.current;
      setLoadingList(true);
      setWorkspaceError(null);
      const effectiveArchived = options?.includeArchivedOverride ?? includeArchived;
      const effectiveHospitalId = options?.hospitalId;
      try {
        const res = await fetchConversations({
          hospital_id: effectiveHospitalId,
          include_archived: effectiveArchived,
          limit: 20,
          offset: 0,
        });
        if (seq !== listSeqRef.current) {
          return;
        }
        setConversations(res.items);
        setTotalConversations(res.total);
        setHasMoreConversations(res.has_more);
        setSelectedHospital(res.selected_hospital);
        setSelectedHospitalId(res.selected_hospital.id);
        setActiveAssignments(res.active_assignments);
        setAiStatus(res.ai_status);

        const preferred =
          options?.preferredConversationId !== undefined
            ? options.preferredConversationId
            : selectedConversationRef.current;
        const match = preferred ? res.items.find((item) => item.id === preferred) : undefined;
        const nextSelection = match ?? res.items[0] ?? null;

        if (nextSelection) {
          setSelectedConversationId(nextSelection.id);
          void loadConversationDetail(nextSelection.id);
        } else {
          setSelectedConversationId(null);
          setActiveConversation(null);
          setMessages([]);
          setMessagesTotal(0);
          setMessagesHasMore(false);
          setMemory(null);
        }
      } catch (err) {
        if (seq === listSeqRef.current) {
          setWorkspaceError(extractApiErrorMessage(err, 'Unable to load AI conversations.'));
        }
      } finally {
        if (seq === listSeqRef.current) {
          setLoadingList(false);
        }
      }
    },
    [includeArchived, loadConversationDetail]
  );

  useEffect(() => {
    void loadConversations();
    // Initial mount load scoped to user's primary active hospital
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSelectHospital = (nextHospitalId: string) => {
    setSelectedHospitalId(nextHospitalId);
    setSelectedConversationId(null);
    setActiveConversation(null);
    setMessages([]);
    setMemory(null);
    setCurrentDraft(null);
    setExtractionError(null);
    setActiveView('chat');
    void loadConversations({ hospitalId: nextHospitalId, preferredConversationId: null });
  };

  const handleToggleIncludeArchived = (next: boolean) => {
    setIncludeArchived(next);
    void loadConversations({
      hospitalId: selectedHospitalId,
      includeArchivedOverride: next,
    });
  };

  const handleLoadMoreConversations = async () => {
    if (!hasMoreConversations || loadingList) {
      return;
    }
    setLoadingList(true);
    try {
      const res = await fetchConversations({
        hospital_id: selectedHospitalId,
        include_archived: includeArchived,
        limit: 20,
        offset: conversations.length,
      });
      setConversations((prev) => {
        const seen = new Set(prev.map((c) => c.id));
        return [...prev, ...res.items.filter((item) => !seen.has(item.id))];
      });
      setTotalConversations(res.total);
      setHasMoreConversations(res.has_more);
    } catch (err) {
      setWorkspaceError(extractApiErrorMessage(err, 'Unable to load more conversations.'));
    } finally {
      setLoadingList(false);
    }
  };

  const handleCreateConversation = async () => {
    if (!selectedHospitalId || creating) {
      return;
    }
    setCreating(true);
    setWorkspaceError(null);
    setSendError(null);
    setFailedPrompt(null);
    try {
      const created = await createConversation({ hospital_id: selectedHospitalId });
      setConversations((prev) => [created, ...prev]);
      setTotalConversations((prev) => prev + 1);
      setSelectedConversationId(created.id);
      setActiveConversation(created);
      setMessages([]);
      setMessagesTotal(0);
      setMessagesHasMore(false);
      setMemory(null);
      setCurrentDraft(null);
      setExtractionError(null);
      setActiveView('chat');
      setIsRenaming(false);
      setMobileSidebarOpen(false);
    } catch (err) {
      setWorkspaceError(extractApiErrorMessage(err, 'Unable to start a new AI conversation.'));
    } finally {
      setCreating(false);
    }
  };

  const handleSelectConversation = (conversationId: string) => {
    setSelectedConversationId(conversationId);
    setMobileSidebarOpen(false);
    setActiveView('chat');
    void loadConversationDetail(conversationId);
  };

  const loadSavedDrafts = useCallback(
    async (filterOverride?: DraftExtractionStatus | '') => {
      if (!isReferring) {
        return;
      }
      const effectiveFilter = filterOverride !== undefined ? filterOverride : draftStatusFilter;
      setLoadingDrafts(true);
      setExtractionError(null);
      try {
        const res = await fetchReferralDrafts({
          hospital_id: selectedHospitalId,
          extraction_status: effectiveFilter || undefined,
          limit: 20,
          offset: 0,
        });
        setSavedDrafts(res.items);
      } catch (err) {
        setExtractionError(extractApiErrorMessage(err, 'Unable to load saved referral drafts.'));
      } finally {
        setLoadingDrafts(false);
      }
    },
    [isReferring, draftStatusFilter, selectedHospitalId]
  );

  const handleExtractReferral = async () => {
    if (!isReferring || !activeConversation || extracting) {
      return;
    }
    setExtracting(true);
    setExtractionError(null);
    try {
      const extracted = await extractConversationReferral(activeConversation.id);
      setCurrentDraft(extracted);
      setActiveConversation((prev) =>
        prev ? { ...prev, referral_draft_id: extracted.id } : prev
      );
      setConversations((prev) =>
        prev.map((c) =>
          c.id === activeConversation.id ? { ...c, referral_draft_id: extracted.id } : c
        )
      );
      setActiveView('draft');
    } catch (err) {
      setExtractionError(
        extractApiErrorMessage(err, 'Unable to extract structured referral information.')
      );
    } finally {
      setExtracting(false);
    }
  };

  const handleOpenSavedDraft = async (summary: ReferralDraftSummary) => {
    setExtractionError(null);
    try {
      const detail = await fetchReferralDraftDetail(summary.id);
      if (summary.conversation_id) {
        setSelectedConversationId(summary.conversation_id);
        await loadConversationDetail(summary.conversation_id);
      } else {
        setSelectedConversationId(null);
        setActiveConversation(null);
      }
      setCurrentDraft(detail);
      setActiveView('draft');
    } catch (err) {
      setExtractionError(extractApiErrorMessage(err, 'Unable to open saved referral draft.'));
    }
  };

  const handleLoadEarlierMessages = async () => {
    if (!activeConversation || !messagesHasMore || loadingDetail) {
      return;
    }
    setLoadingDetail(true);
    try {
      const older = await fetchConversationDetail(activeConversation.id, {
        limit: 50,
        offset: messages.length,
      });
      setMessages((prev) => {
        const existingIds = new Set(prev.map((m) => m.id));
        const prepended = older.messages.filter((m) => !existingIds.has(m.id));
        return [...prepended, ...prev];
      });
      setMessagesHasMore(older.messages_has_more);
      setMessagesTotal(older.messages_total);
    } catch (err) {
      setSendError(extractApiErrorMessage(err, 'Unable to load earlier messages.'));
    } finally {
      setLoadingDetail(false);
    }
  };

  const dispatchMessage = async (contentToSend: string) => {
    if (!activeConversation || sending) {
      return;
    }
    const trimmed = contentToSend.trim();
    if (!trimmed) {
      return;
    }

    setSending(true);
    setSendError(null);
    setFailedPrompt(null);
    try {
      const result = await sendConversationMessage(activeConversation.id, trimmed);
      setMessages((prev) => [...prev, result.user_message, result.assistant_message]);
      setMessagesTotal((prev) => prev + 2);
      setActiveConversation(result.conversation);
      setMemory(result.memory);
      setConversations((prev) => {
        const others = prev.filter((c) => c.id !== result.conversation.id);
        return [result.conversation, ...others];
      });
      setDraftMessage('');
    } catch (err) {
      const status =
        typeof err === 'object' && err !== null && 'response' in err
          ? (err as { response?: { status?: number } }).response?.status
          : undefined;
      setFailedPrompt(status === 422 ? null : trimmed);
      setSendError(extractApiErrorMessage(err, 'Unable to obtain an AI response.'));
    } finally {
      setSending(false);
    }
  };

  const handleFormSubmit = (event: FormEvent) => {
    event.preventDefault();
    void dispatchMessage(draftMessage);
  };

  const handleComposerKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      void dispatchMessage(draftMessage);
    }
  };

  const handleSaveRename = async (event: FormEvent) => {
    event.preventDefault();
    if (!activeConversation || savingRename) {
      return;
    }
    const cleaned = renameDraft.trim();
    if (!cleaned) {
      return;
    }
    setSavingRename(true);
    try {
      const updated = await renameConversation(activeConversation.id, cleaned);
      setActiveConversation(updated);
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      setIsRenaming(false);
    } catch (err) {
      setWorkspaceError(extractApiErrorMessage(err, 'Unable to rename conversation.'));
    } finally {
      setSavingRename(false);
    }
  };

  const handleConfirmArchive = async () => {
    if (!activeConversation || archiving) {
      return;
    }
    setArchiving(true);
    try {
      const archived = await archiveConversation(activeConversation.id);
      setConfirmArchiveOpen(false);
      if (includeArchived) {
        setActiveConversation(archived);
        setConversations((prev) => prev.map((c) => (c.id === archived.id ? archived : c)));
      } else {
        const remaining = conversations.filter((c) => c.id !== archived.id);
        setConversations(remaining);
        setTotalConversations((prev) => Math.max(0, prev - 1));
        const nextThread = remaining[0] ?? null;
        if (nextThread) {
          setSelectedConversationId(nextThread.id);
          void loadConversationDetail(nextThread.id);
        } else {
          setSelectedConversationId(null);
          setActiveConversation(null);
          setMessages([]);
          setMemory(null);
        }
      }
    } catch (err) {
      setWorkspaceError(extractApiErrorMessage(err, 'Unable to archive conversation.'));
    } finally {
      setArchiving(false);
    }
  };

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2.5 py-0.5 text-xs font-medium text-clinical-800">
              <BotMessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
              {isReferring ? 'AI Referral Assistant' : 'AI Intake Assistant'}
            </div>
            <h1 className="mt-1.5 text-xl font-semibold tracking-tight text-slate-900">
              {isReferring
                ? 'Hospital-Scoped AI Referral Conversation Workspace'
                : 'Hospital-Scoped AI Receiving Consultation Workspace'}
            </h1>
            <p className="mt-0.5 text-xs text-slate-600">
              {selectedHospital
                ? `Active Scope: ${selectedHospital.name} (${selectedHospital.code})`
                : 'Authorized liaison workspace with persistent conversation memory.'}
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 md:hidden"
            >
              <PanelLeft className="h-4 w-4" aria-hidden="true" />
              <span>{mobileSidebarOpen ? 'Hide Threads' : `Threads (${totalConversations})`}</span>
            </button>

            <button
              type="button"
              onClick={() =>
                void loadConversations({
                  hospitalId: selectedHospitalId,
                  preferredConversationId: selectedConversationId,
                })
              }
              disabled={loadingList}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingList ? 'animate-spin' : ''}`} aria-hidden="true" />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        <div className="mt-4 flex items-start gap-2.5 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
          <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-clinical-700" aria-hidden="true" />
          <p>
            <span className="font-semibold text-slate-900">Clinical Safety Notice:</span> AI responses
            provide coordination assistance only and are not a confirmed medical diagnosis or automated
            clinical validation. All referral approvals and submissions remain liaison-controlled.
          </p>
        </div>

        {aiStatus && !aiStatus.available && (
          <div
            role="status"
            aria-live="polite"
            className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900"
          >
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" aria-hidden="true" />
              <div>
                <p className="font-semibold">AI Provider Unavailable ({aiStatus.provider})</p>
                <p className="mt-0.5">{aiStatus.message}</p>
              </div>
            </div>
            {isReferring && (
              <Link
                to="/referring/create"
                className="inline-flex shrink-0 items-center rounded-lg bg-clinical-700 px-3 py-1.5 text-xs font-semibold text-white hover:bg-clinical-800"
              >
                Switch to Manual Referral Form
              </Link>
            )}
          </div>
        )}
      </section>

      {workspaceError && (
        <FeedbackBanner
          variant="error"
          message={workspaceError}
          onDismiss={() => setWorkspaceError(null)}
        />
      )}

      {extractionError && (
        <FeedbackBanner
          variant="error"
          message={extractionError}
          onDismiss={() => setExtractionError(null)}
        />
      )}

      {extracting && (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center gap-2.5 rounded-xl border border-clinical-600/20 bg-clinical-50 px-4 py-3 text-xs font-medium text-clinical-900"
        >
          <RefreshCw className="h-4 w-4 animate-spin text-clinical-700" aria-hidden="true" />
          <span>Extracting referral information into structured draft...</span>
        </div>
      )}

      {isReferring && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 shadow-sm">
          <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Workspace views">
            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'chat'}
              onClick={() => setActiveView('chat')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                activeView === 'chat'
                  ? 'bg-clinical-700 text-white'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              <MessageSquare className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Conversation</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'draft'}
              disabled={!currentDraft}
              onClick={() => setActiveView('draft')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${
                activeView === 'draft'
                  ? 'bg-clinical-700 text-white'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              <FileSearch className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                Extracted Draft
                {currentDraft ? ` (${currentDraft.summary.extracted_fields_count})` : ''}
              </span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={activeView === 'saved_drafts'}
              onClick={() => {
                setActiveView('saved_drafts');
                void loadSavedDrafts();
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                activeView === 'saved_drafts'
                  ? 'bg-clinical-700 text-white'
                  : 'text-slate-700 hover:bg-slate-100'
              }`}
            >
              <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Saved Drafts</span>
            </button>
          </div>

          {activeConversation && activeView !== 'saved_drafts' && (
            <button
              type="button"
              onClick={() => void handleExtractReferral()}
              disabled={extracting || sending || messagesTotal === 0}
              className="inline-flex items-center gap-1.5 rounded-lg bg-clinical-700 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-clinical-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <FileSearch className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                {extracting
                  ? 'Extracting...'
                  : currentDraft
                    ? 'Extract Referral Information'
                    : 'Extract Referral Information'}
              </span>
            </button>
          )}
        </div>
      )}

      {isReferring && activeView === 'saved_drafts' ? (
        <SavedDraftsPanel
          drafts={savedDrafts}
          loading={loadingDrafts}
          statusFilter={draftStatusFilter}
          onStatusFilterChange={(next) => {
            setDraftStatusFilter(next);
            void loadSavedDrafts(next);
          }}
          onRefresh={() => void loadSavedDrafts()}
          onOpenDraft={(summary) => void handleOpenSavedDraft(summary)}
        />
      ) : isReferring && activeView === 'draft' && currentDraft ? (
        <ReferralDraftPanel
          draft={currentDraft}
          onDraftUpdated={(updated) => setCurrentDraft(updated)}
        />
      ) : (
      <div className="grid grid-cols-1 gap-4 md:grid-cols-12">
        <div
          className={`${
            mobileSidebarOpen ? 'block' : 'hidden'
          } md:col-span-4 md:block lg:col-span-4 md:h-[620px]`}
        >
          <AIConversationSidebar
            conversations={conversations}
            selectedConversationId={selectedConversationId}
            selectedHospitalId={selectedHospitalId}
            activeAssignments={activeAssignments}
            includeArchived={includeArchived}
            loadingList={loadingList}
            creating={creating}
            hasMore={hasMoreConversations}
            onSelectHospital={handleSelectHospital}
            onSelectConversation={handleSelectConversation}
            onCreateConversation={() => void handleCreateConversation()}
            onToggleIncludeArchived={handleToggleIncludeArchived}
            onLoadMore={() => void handleLoadMoreConversations()}
          />
        </div>

        <section
          aria-label="Active AI conversation pane"
          className="flex h-[620px] flex-col rounded-xl border border-slate-200 bg-white shadow-sm md:col-span-8 lg:col-span-8"
        >
          {!activeConversation ? (
            <div className="flex flex-1 flex-col items-center justify-center p-8 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-clinical-50 text-clinical-700">
                <BotMessageSquare className="h-6 w-6" aria-hidden="true" />
              </div>
              <h2 className="mt-4 text-base font-semibold text-slate-900">
                {loadingList ? 'Loading AI Workspace...' : 'No Conversation Selected'}
              </h2>
              <p className="mt-1.5 max-w-md text-sm text-slate-600">
                {loadingList
                  ? 'Retrieving your authorized hospital conversation threads.'
                  : 'Start a new conversation to organize patient referral coordination details cleanly within your hospital scope.'}
              </p>
              {!loadingList && (
                <button
                  type="button"
                  onClick={() => void handleCreateConversation()}
                  disabled={creating || !selectedHospitalId}
                  className="mt-5 inline-flex items-center gap-2 rounded-lg bg-clinical-700 px-4 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-clinical-800 disabled:opacity-60"
                >
                  <BotMessageSquare className="h-4 w-4" aria-hidden="true" />
                  <span>Start New Conversation</span>
                </button>
              )}
            </div>
          ) : (
            <>
              <header className="border-b border-slate-200 px-5 py-3.5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    {isRenaming ? (
                      <form onSubmit={(e) => void handleSaveRename(e)} className="flex items-center gap-2">
                        <input
                          type="text"
                          value={renameDraft}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          aria-label="Conversation title"
                          maxLength={255}
                          className="w-full max-w-sm rounded-lg border border-slate-300 px-2.5 py-1 text-sm font-medium text-slate-900 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20"
                        />
                        <button
                          type="submit"
                          disabled={savingRename || !renameDraft.trim()}
                          aria-label="Save conversation title"
                          className="inline-flex items-center rounded-lg bg-clinical-700 p-1.5 text-white hover:bg-clinical-800 disabled:opacity-60"
                        >
                          <Check className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setIsRenaming(false)}
                          aria-label="Cancel rename"
                          className="inline-flex items-center rounded-lg border border-slate-300 p-1.5 text-slate-600 hover:bg-slate-50"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </form>
                    ) : (
                      <div className="flex items-center gap-2">
                        <h2 className="truncate text-base font-semibold text-slate-900">
                          {activeConversation.title}
                        </h2>
                        <button
                          type="button"
                          onClick={() => {
                            setRenameDraft(activeConversation.title);
                            setIsRenaming(true);
                          }}
                          aria-label="Rename conversation"
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                        >
                          <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                        </button>
                      </div>
                    )}
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                      {activeConversation.hospital && (
                        <span className="font-medium text-slate-700">
                          {activeConversation.hospital.code}
                        </span>
                      )}
                      <span>{messagesTotal} messages</span>
                      {activeConversation.status === 'ARCHIVED' && (
                        <span className="rounded-full bg-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                          Archived
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {memory?.summary_text && (
                      <button
                        type="button"
                        onClick={() => setShowMemorySummary((prev) => !prev)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-xs font-medium text-sky-800 hover:bg-sky-100"
                      >
                        <Database className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Memory ({memory.summarized_message_count} compacted)</span>
                      </button>
                    )}

                    {activeConversation.status !== 'ARCHIVED' && (
                      <button
                        type="button"
                        onClick={() => setConfirmArchiveOpen(true)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Archive className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Archive</span>
                      </button>
                    )}
                  </div>
                </div>

                {showMemorySummary && memory?.summary_text && (
                  <div className="mt-3 rounded-lg border border-sky-200 bg-sky-50/70 p-3 text-xs text-sky-900">
                    <p className="font-semibold">
                      Persisted Context Memory (up to turn #{memory.summarized_until_sequence}):
                    </p>
                    <p className="mt-1 whitespace-pre-wrap leading-relaxed text-sky-800">
                      {memory.summary_text}
                    </p>
                  </div>
                )}
              </header>

              <div className="flex-1 space-y-4 overflow-y-auto bg-slate-50/60 p-5">
                {messagesHasMore && (
                  <div className="flex justify-center">
                    <button
                      type="button"
                      onClick={() => void handleLoadEarlierMessages()}
                      disabled={loadingDetail}
                      className="inline-flex items-center gap-1.5 rounded-full border border-slate-300 bg-white px-3.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm hover:bg-slate-50 disabled:opacity-60"
                    >
                      <History className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{loadingDetail ? 'Loading earlier...' : 'Load Earlier Messages'}</span>
                    </button>
                  </div>
                )}

                {loadingDetail && messages.length === 0 ? (
                  <div
                    role="status"
                    className="flex items-center justify-center py-10 text-sm text-slate-500"
                  >
                    Loading conversation history...
                  </div>
                ) : messages.length === 0 ? (
                  <div className="mx-auto my-8 max-w-md rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center shadow-sm">
                    <p className="text-sm font-semibold text-slate-900">
                      Ready for Referral Coordination Context
                    </p>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-600">
                      {isReferring
                        ? 'Describe synthetic case details, urgency, and required clinical capabilities to prepare coordination notes with your assistant.'
                        : 'Ask for structured coordination checklists or summarize incoming referral readiness considerations for your facility.'}
                    </p>
                  </div>
                ) : (
                  messages.map((msg) => <AIMessageBubble key={msg.id} message={msg} />)
                )}

                {sending && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-xs font-medium text-slate-600 shadow-sm"
                  >
                    <RefreshCw className="h-3.5 w-3.5 animate-spin text-clinical-700" aria-hidden="true" />
                    <span>Generating AI advisory response...</span>
                  </div>
                )}

                <div ref={messagesEndRef} />
              </div>

              <footer className="border-t border-slate-200 bg-white p-4">
                {sendError && (
                  <div
                    role="alert"
                    className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-900"
                  >
                    <span>{sendError}</span>
                    {failedPrompt && (
                      <button
                        type="button"
                        onClick={() => void dispatchMessage(failedPrompt)}
                        disabled={sending}
                        className="inline-flex items-center gap-1 rounded-md bg-rose-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-rose-800 disabled:opacity-60"
                      >
                        <RefreshCw className="h-3 w-3" aria-hidden="true" />
                        <span>Retry</span>
                      </button>
                    )}
                  </div>
                )}

                {activeConversation.status === 'ARCHIVED' ? (
                  <div className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3 text-center text-xs text-slate-600">
                    This conversation is archived and read-only. Start a new conversation to continue.
                  </div>
                ) : (
                  <form onSubmit={handleFormSubmit} className="space-y-2">
                    <div className="flex items-end gap-2.5">
                      <label htmlFor="ai-message-input" className="sr-only">
                        Message to AI Assistant
                      </label>
                      <textarea
                        id="ai-message-input"
                        rows={2}
                        maxLength={4000}
                        value={draftMessage}
                        onChange={(e) => setDraftMessage(e.target.value)}
                        onKeyDown={handleComposerKeyDown}
                        placeholder="Enter referral coordination question or non-identifying case context..."
                        disabled={sending}
                        className="min-h-[44px] flex-1 resize-none rounded-lg border border-slate-300 px-3.5 py-2 text-sm text-slate-900 placeholder:text-slate-400 focus:border-clinical-600 focus:outline-none focus:ring-2 focus:ring-clinical-600/20 disabled:bg-slate-50"
                      />
                      <button
                        type="submit"
                        disabled={sending || !draftMessage.trim()}
                        className="inline-flex h-[44px] items-center gap-1.5 rounded-lg bg-clinical-700 px-4 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-clinical-800 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <Send className="h-4 w-4" aria-hidden="true" />
                        <span>Send</span>
                      </button>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                      <span>
                        Press Enter to send · Do not enter patient names, IDs, phones, emails, DOBs, or addresses.
                      </span>
                      <span>{draftMessage.length}/4000</span>
                    </div>
                  </form>
                )}
              </footer>
            </>
          )}
        </section>
      </div>
      )}

      <ConfirmDialog
        isOpen={confirmArchiveOpen}
        title="Archive Conversation"
        description="Archived conversations remain preserved in history as read-only records and can still be viewed using the archived filter."
        confirmLabel="Archive Conversation"
        variant="primary"
        loading={archiving}
        onConfirm={() => void handleConfirmArchive()}
        onCancel={() => setConfirmArchiveOpen(false)}
      />
    </div>
  );
}
