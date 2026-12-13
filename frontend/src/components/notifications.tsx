"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Icon } from "./icon";
import { useState } from "react";
import useSWR from "swr";
import clsx from "clsx";

import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import { fetcher, request, session, type Paginated } from "@/lib/api";
import { safeInternalPath } from "@/lib/navigation";
import { relativeTime } from "@/components/primitives";

export type Severity = "info" | "warning" | "critical";

export interface Notification {
  id: string;
  event_type: string;
  severity: Severity;
  title: string;
  body: string;
  target: { type: string; id: string | null; path: string };
  payload: Record<string, unknown>;
  count: number;
  created_at: string;
  last_occurred_at: string;
  read_at: string | null;
  is_read: boolean;
}

export interface NotificationSummary {
  unread: number;
  by_severity: Record<string, number>;
  highest_severity: Severity | null;
  latest_at: string | null;
}

const SEVERITY_DOT: Record<Severity, string> = {
  info: "bg-accent",
  warning: "bg-warn",
  critical: "bg-bad",
};

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const toast = useToast();

  const summary = useSWR<NotificationSummary>(
    session.isSignedIn() ? "/notifications/summary/" : null,
    fetcher,
    {
      refreshInterval: 20_000,
      shouldRetryOnError: false,
    },
  );

  const feed = useSWR<Paginated<Notification>>(
    open ? "/notifications/?page_size=25&page=" + page : null,
    fetcher,
    { refreshInterval: page === 1 ? 20000 : 0 },
  );

  const unread = summary.data?.unread ?? 0;
  const highest = summary.data?.highest_severity ?? "info";

  async function markRead(id: string) {
    try {
      await request(`/notifications/${id}/read/`, { method: "POST" });
      await Promise.all([feed.mutate(), summary.mutate()]);
    } catch (error) {
      toast.error("Could not mark the notification as read", error);
    }
  }

  async function markAllRead() {
    try {
      const result = await request<{ marked_read: number }>(
        "/notifications/read-all/",
        {
          method: "POST",
        },
      );
      await Promise.all([feed.mutate(), summary.mutate()]);
      toast.success(
        result.marked_read === 0
          ? "Nothing was unread."
          : `Marked ${result.marked_read} as read.`,
      );
    } catch (error) {
      toast.error("Could not mark these as read", error);
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={() => {
          setPage(1);
          setOpen(true);
        }}
        aria-label={
          unread === 0 ? "Notifications" : `Notifications, ${unread} unread`
        }
        className="relative rounded-md p-1.5 text-ink-faint transition-colors hover:bg-surface-muted hover:text-ink"
      >
        <Icon name="bell" size={19} />
        {unread > 0 && (
          <span
            className={clsx(
              "absolute -end-0.5 -top-0.5 grid min-w-[15px] place-items-center rounded-full px-1 text-[10px] font-semibold",
              highest === "info" ? "text-white" : "text-surface",
              SEVERITY_DOT[highest],
            )}
          >
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        variant="sheet"
        title="Notifications"
        description={
          unread === 0
            ? "Nothing unread."
            : `${unread} unread. Repeated events are grouped together.`
        }
        footer={
          <>
            <Link
              href="/settings#notifications"
              onClick={() => setOpen(false)}
              className="me-auto text-[12.5px] text-ink-muted underline-offset-2 hover:text-ink hover:underline"
            >
              Notification settings
            </Link>
            <button
              type="button"
              onClick={() => void markAllRead()}
              disabled={unread === 0}
              className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink transition-colors hover:border-line-strong disabled:opacity-50"
            >
              Mark all read
            </button>
          </>
        }
      >
        {feed.error && (
          <p className="rounded-lg border border-bad/30 bg-bad-soft px-3 py-2 text-[13px] text-bad">
            {feed.error instanceof Error
              ? feed.error.message
              : "The feed could not be loaded."}
          </p>
        )}
        {!feed.data && !feed.error && (
          <p className="text-[13px] text-ink-muted">Loading…</p>
        )}
        {feed.data?.results.length === 0 && (
          <p className="text-[13px] text-ink-muted">
            Nothing yet. Runs, exports and delivery failures show up here as
            they happen.
          </p>
        )}
        <ul className="space-y-1">
          {(feed.data?.results ?? []).map((item) => (
            <NotificationRow
              key={item.id}
              item={item}
              onRead={() => void markRead(item.id)}
              onNavigate={() => setOpen(false)}
            />
          ))}
        </ul>
        {(page > 1 || feed.data?.next) && (
          <div className="mt-3 flex items-center justify-between border-t border-line pt-2 text-[13px]">
            <button
              type="button"
              className="rounded-lg p-2 text-accent disabled:text-ink-muted"
              disabled={page === 1 || feed.isLoading}
              onClick={() => setPage(page - 1)}
            >
              Previous
            </button>
            <span aria-live="polite">Page {page}</span>
            <button
              type="button"
              className="rounded-lg p-2 text-accent disabled:text-ink-muted"
              disabled={!feed.data?.next || feed.isLoading}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        )}
      </Dialog>
    </>
  );
}

function NotificationRow({
  item,
  onRead,
  onNavigate,
}: {
  item: Notification;
  onRead: () => void;
  onNavigate: () => void;
}) {
  const router = useRouter();

  const go = () => {
    if (!item.is_read) onRead();
    if (item.target.path) {
      router.push(safeInternalPath(item.target.path));
      onNavigate();
    }
  };

  return (
    <li>
      <div
        className={clsx(
          "relative flex gap-2.5 rounded-lg border px-3 py-3 transition-colors [overflow-wrap:anywhere]",
          item.target.path &&
            "cursor-pointer hover:border-line-strong hover:bg-surface-muted",
          item.is_read
            ? "border-line bg-transparent"
            : "border-line bg-surface-sunken",
        )}
      >
        {item.target.path && (
          <button
            type="button"
            onClick={go}
            aria-label={item.title}
            className="absolute inset-0 rounded-lg"
          />
        )}
        <span
          aria-hidden
          className={clsx(
            "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
            item.is_read ? "bg-line-strong" : SEVERITY_DOT[item.severity],
          )}
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2">
            <p
              className={clsx(
                "min-w-0 flex-1 text-[13px] leading-snug",
                item.is_read ? "text-ink-muted" : "font-medium text-ink",
              )}
            >
              {item.title}
            </p>
            {item.count > 1 && (
              <span className="delta shrink-0 bg-surface-muted text-ink-muted">
                ×{item.count}
              </span>
            )}
          </div>
          {item.body && (
            <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
              {item.body}
            </p>
          )}
          <p className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-ink-faint">
            <span className="font-mono">{item.event_type}</span>
            <span>·</span>
            <span>{relativeTime(item.last_occurred_at)}</span>
          </p>
        </div>
        {!item.is_read && (
          <button
            type="button"
            onClick={(event) => {
              event.stopPropagation();
              onRead();
            }}
            aria-label="Mark as read"
            title="Mark as read"
            className="relative shrink-0 self-start rounded-md p-2 text-ink-faint hover:bg-surface-muted transition-colors hover:text-ink"
          >
            <svg
              viewBox="0 0 24 24"
              className="h-3.5 w-3.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M20 6L9 17l-5-5" />
            </svg>
          </button>
        )}
      </div>
    </li>
  );
}
