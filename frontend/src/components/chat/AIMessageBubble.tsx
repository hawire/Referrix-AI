import { Bot, ShieldAlert, UserRound } from 'lucide-react';
import type { ConversationMessage } from '../../types/ai';
import { AIMessageSourcesPanel } from './AIMessageSourcesPanel';

export function AIMessageBubble({ message }: { message: ConversationMessage }) {
  const isUser = message.role === 'USER';
  const formattedTime = new Date(message.created_at).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  });

  if (isUser) {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-sm bg-clinical-700 px-4 py-3 text-sm text-white shadow-sm sm:max-w-[75%]">
          <div className="mb-1 flex items-center justify-end gap-2 text-[11px] text-clinical-100">
            <span className="font-semibold">You (Liaison)</span>
            <UserRound className="h-3.5 w-3.5" aria-hidden="true" />
          </div>
          <p className="whitespace-pre-wrap break-words leading-relaxed">{message.content}</p>
          <p className="mt-1.5 text-right text-[10px] text-clinical-100/80">{formattedTime}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="flex justify-start">
      <div className="max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-4 py-3 text-sm text-slate-900 shadow-sm sm:max-w-[80%]">
        <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-clinical-50 px-2 py-0.5 text-[11px] font-semibold text-clinical-800 ring-1 ring-clinical-600/20">
            <Bot className="h-3.5 w-3.5" aria-hidden="true" />
            AI Assistant · Advisory
          </span>
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            {message.model_name && <span className="font-mono">{message.model_name}</span>}
            <span>{formattedTime}</span>
          </div>
        </div>
        <p className="whitespace-pre-wrap break-words leading-relaxed text-slate-800">
          {message.content}
        </p>
        <AIMessageSourcesPanel message={message} />
        <div className="mt-2 flex items-center gap-1.5 border-t border-slate-100 pt-1.5 text-[11px] text-slate-500">
          <ShieldAlert className="h-3 w-3 shrink-0 text-amber-600" aria-hidden="true" />
          <span>Advisory coordination text — not a diagnosis or automated referral action.</span>
        </div>
      </div>
    </div>
  );
}
