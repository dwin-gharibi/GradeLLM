"use client";

import { Search, RefreshCw } from "lucide-react";
import { TextInput, SelectInput, Button } from "@/components/panels/form";
import { useSearchTerm } from "@/components/cohort-controls";
import { SceneHeader } from "@/components/extension-header";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import useSWR from "swr";
import clsx from "clsx";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  relativeTime,
} from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { fetcher, type Paginated } from "@/lib/api";

interface Entry {
  id: string;
  action: string;
  actor_email: string;
  actor_label: string;
  target_type: string;
  target_id: string;
  payload: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

function tone(action: string): string {
  if (/(deleted|revoked|removed|rolled_back|purged)/.test(action))
    return "text-bad";
  if (/(released|created|issued|added)/.test(action)) return "text-ok";
  if (/(updated|changed|rotated|override)/.test(action)) return "text-accent";
  return "text-ink-muted";
}

export default function AuditPage() {
  return (
    <Suspense fallback={<Loading />}>
      <AuditTrail />
    </Suspense>
  );
}

function AuditTrail() {
  const params = useSearchParams();
  const [action, setAction] = useState(params.get("action") ?? "");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<Entry | null>(null);

  const search = new URLSearchParams({ page: String(page), page_size: "50" });
  if (action) search.set("action", action);
  const term = useSearchTerm(query);
  if (term) search.set("search", term);

  const entries = useSWR<Paginated<Entry>>(`/audit/?${search}`, fetcher, {
    refreshInterval: page === 1 ? 30000 : 0,
  });
  const actions = useSWR<{ actions: { action: string; count: number }[] }>(
    "/audit/actions/",
    fetcher,
  );

  if (entries.error) return <ErrorNote error={entries.error} />;

  return (
    <div className="space-y-5">
      <SceneHeader scene="trace">
        <h1 className="text-2xl font-semibold tracking-tight">
          Audit{" "}
          {entries.data && (
            <span className="text-ink-faint">({entries.data.count})</span>
          )}
        </h1>
        <p className="mt-1 text-[13px] text-ink-muted">
          See who changed a record, what changed and when.
        </p>
      </SceneHeader>

      <div className="flex flex-wrap items-end gap-3">
        <label className="min-w-0 flex-[2_1_18rem] space-y-1.5 text-[13px] font-medium">
          <span>Search</span>
          <span className="relative block">
            <Search
              aria-hidden
              size={16}
              className="absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
            />
            <TextInput
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Find an action, person or ID"
              className="ps-9"
            />
          </span>
        </label>
        <label className="min-w-0 flex-[1_1_11rem] space-y-1.5 text-[13px] font-medium">
          <span>Action</span>
          <SelectInput
            value={action}
            onChange={(e) => {
              setAction(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Everything</option>
            {action &&
              !actions.data?.actions.some((item) => item.action === action) && (
                <option value={action}>{action}</option>
              )}
            {(actions.data?.actions ?? []).map((row) => (
              <option key={row.action} value={row.action}>
                {row.action} ({row.count})
              </option>
            ))}
          </SelectInput>
        </label>
        <Button
          aria-label="Refresh audit log"
          title="Refresh audit log"
          disabled={entries.isValidating || actions.isValidating}
          onClick={() => {
            void entries.mutate();
            void actions.mutate();
          }}
        >
          <RefreshCw
            aria-hidden
            size={16}
            className={entries.isValidating ? "animate-spin" : ""}
          />
        </Button>
        {(action || query) && (
          <Button
            tone="quiet"
            onClick={() => {
              setAction("");
              setQuery("");
              setPage(1);
            }}
          >
            Clear
          </Button>
        )}
      </div>
      {actions.error && (
        <p role="alert" className="text-sm text-warn">
          Action filters could not be loaded.
        </p>
      )}
      <Card
        title="Change history"
        subtitle={
          entries.data
            ? "Page " + page + " · " + entries.data.count + " events"
            : undefined
        }
      >
        {!entries.data ? (
          <Loading />
        ) : entries.data.results.length === 0 ? (
          <Empty>
            {action || query
              ? "No audit entries match. Try a different action or search term."
              : "No activity has been recorded in this workspace yet."}
          </Empty>
        ) : (
          <ol className="relative space-y-0">
            {entries.data.results.map((entry, index) => (
              <li key={entry.id} className="relative flex gap-3 ps-1">
                <span
                  aria-hidden
                  className="relative flex w-3 shrink-0 justify-center"
                >
                  {index < entries.data!.results.length - 1 && (
                    <span className="absolute top-4 h-full w-px bg-line" />
                  )}
                  <span
                    className={clsx(
                      "relative mt-[13px] h-1.5 w-1.5 rounded-full bg-current",
                      tone(entry.action),
                    )}
                  />
                </span>
                <button
                  type="button"
                  onClick={() => setOpen(entry)}
                  className="min-w-0 flex-1 rounded-md px-2 py-2 text-start transition-colors hover:bg-surface-muted"
                >
                  <span className="flex flex-wrap items-baseline gap-x-2">
                    <span
                      className={clsx(
                        "font-mono text-[12.5px]",
                        tone(entry.action),
                      )}
                    >
                      {entry.action}
                    </span>
                    <span className="text-[12px] text-ink-muted">
                      {entry.actor_email || entry.actor_label || "the system"}
                    </span>
                    <span className="ms-auto shrink-0 text-[11.5px] text-ink-faint">
                      <time
                        dateTime={entry.created_at}
                        title={new Date(entry.created_at).toLocaleString()}
                      >
                        {relativeTime(entry.created_at)}
                      </time>
                    </span>
                  </span>
                  {Object.keys(entry.payload ?? {}).length > 0 && (
                    <span className="mt-0.5 block truncate text-[11.5px] text-ink-faint">
                      {Object.entries(entry.payload)
                        .slice(0, 4)
                        .map(
                          ([key, value]) =>
                            `${key}: ${String(value).slice(0, 60)}`,
                        )
                        .join(" · ")}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ol>
        )}
      </Card>

      {entries.data && (entries.data.next || entries.data.previous) && (
        <div className="flex items-center justify-between text-[12px]">
          <button
            type="button"
            disabled={!entries.data.previous}
            onClick={() => setPage((value) => Math.max(1, value - 1))}
            className="rounded-md border border-line px-3 py-1.5 text-ink-muted disabled:opacity-40 hover:border-line-strong hover:text-ink"
          >
            Newer
          </button>
          <span className="text-ink-faint">Page {page}</span>
          <button
            type="button"
            disabled={!entries.data.next}
            onClick={() => setPage((value) => value + 1)}
            className="rounded-md border border-line px-3 py-1.5 text-ink-muted disabled:opacity-40 hover:border-line-strong hover:text-ink"
          >
            Older
          </button>
        </div>
      )}

      <Dialog
        open={Boolean(open)}
        onClose={() => setOpen(null)}
        size="lg"
        title={open?.action ?? ""}
        description={
          open
            ? `${open.actor_email || open.actor_label || "the system"} · ${new Date(
                open.created_at,
              ).toLocaleString()}`
            : undefined
        }
      >
        {open && (
          <div className="space-y-3 text-[12.5px]">
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
              {open.target_type && (
                <>
                  <dt className="label">Target</dt>
                  <dd className="font-mono text-ink-muted">
                    {open.target_type} {open.target_id}
                  </dd>
                </>
              )}
              {open.ip_address && (
                <>
                  <dt className="label">From</dt>
                  <dd className="font-mono text-ink-muted">
                    {open.ip_address}
                  </dd>
                </>
              )}
            </dl>
            <div>
              <p className="label pb-1">Recorded</p>
              <pre className="overflow-x-auto rounded-lg border border-line bg-surface-sunken p-3 font-mono text-[11.5px] leading-relaxed text-ink-muted">
                {JSON.stringify(open.payload, null, 2)}
              </pre>
            </div>
            <p className="text-[11.5px] text-ink-faint">
              The audit log lists which credentials changed. Their secret values
              stay hidden.
            </p>
          </div>
        )}
      </Dialog>
    </div>
  );
}
