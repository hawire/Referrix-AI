import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bell, CheckCheck, CheckCircle2, RefreshCw } from 'lucide-react';
import {
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from '../api/coordination';
import { extractApiErrorMessage } from '../api/errors';
import { FeedbackBanner } from '../components/common/FeedbackBanner';
import type { NotificationListResponse } from '../types/coordination';

export function NotificationsPage() {
  const [data, setData] = useState<NotificationListResponse | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadNotifications = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listNotifications(unreadOnly);
      setData(res);
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Unable to load notifications.'));
    } finally {
      setLoading(false);
    }
  }, [unreadOnly]);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  const handleMarkRead = async (id: string) => {
    try {
      await markNotificationRead(id);
      await loadNotifications();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to mark notification read.'));
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await markAllNotificationsRead();
      await loadNotifications();
    } catch (err) {
      setError(extractApiErrorMessage(err, 'Failed to mark all notifications read.'));
    }
  };

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Bell className="h-5 w-5 text-clinical-700" aria-hidden="true" />
              <h1 className="text-xl font-semibold text-slate-900">Notifications</h1>
              {data && (
                <span className="rounded-full bg-clinical-100 px-2.5 py-0.5 text-xs font-semibold text-clinical-800">
                  {data.unread_count} unread
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Hospital-scoped workflow updates for submissions, decisions, reroutes, appointments, and transfers (no PHI exposed).
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={unreadOnly}
                onChange={(e) => setUnreadOnly(e.target.checked)}
              />
              <span>Unread only</span>
            </label>

            <button
              type="button"
              onClick={() => void handleMarkAllRead()}
              disabled={!data || data.unread_count === 0}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              <CheckCheck className="h-3.5 w-3.5" />
              <span>Mark All Read</span>
            </button>

            <button
              type="button"
              onClick={() => void loadNotifications()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span>Refresh</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-4">
            <FeedbackBanner variant="error" message={error} />
          </div>
        )}

        {data?.channels && (
          <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-3">
            {data.channels.map((ch) => (
              <div
                key={ch.channel}
                className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px]"
              >
                <p className="font-semibold text-slate-900">
                  {ch.channel} · <span className="font-mono uppercase">{ch.status}</span>
                </p>
                <p className="mt-0.5 text-slate-500">{ch.detail}</p>
              </div>
            ))}
          </div>
        )}

        <div className="mt-5 space-y-2.5">
          {!loading && data && data.items.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 p-6 text-center text-xs text-slate-600">
              No workflow notifications in this view.
            </div>
          ) : (
            (data?.items ?? []).map((item) => (
              <div
                key={item.id}
                className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border p-3.5 text-xs ${
                  item.is_read
                    ? 'border-slate-200 bg-white'
                    : 'border-clinical-600/30 bg-clinical-50/40'
                }`}
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-slate-900">{item.title}</span>
                    {item.hospital_code && (
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px]">
                        {item.hospital_code}
                      </span>
                    )}
                    <span className="text-[11px] text-slate-400">
                      {new Date(item.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="text-slate-600">{item.message}</p>
                </div>

                <div className="flex items-center gap-2">
                  {item.referral_id && (
                    <Link
                      to={`/referrals/${item.referral_id}`}
                      className="rounded border border-clinical-600/30 bg-white px-2.5 py-1 font-semibold text-clinical-800 hover:bg-clinical-50"
                    >
                      View Referral
                    </Link>
                  )}
                  {!item.is_read ? (
                    <button
                      type="button"
                      onClick={() => void handleMarkRead(item.id)}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-700" />
                      <span>Mark Read</span>
                    </button>
                  ) : (
                    <span className="text-[11px] text-slate-400">Read</span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </div>
  );
}
