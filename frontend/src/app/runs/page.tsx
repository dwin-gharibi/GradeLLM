"use client";

import { SceneHeader } from "@/components/extension-header";
import useSWR from "swr";
import Link from "next/link";
import { TransferLink } from "../exports/transfer-link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import {
  actionLink,
  filterStyle,
  Initials,
  SearchBox,
  useCohortAccess,
  useSearchTerm,
} from "@/components/cohort-controls";
import { Icon } from "@/components/icon";
import { fetcher, type Paginated } from "@/lib/api";
import {
  Card,
  ConfidenceBar,
  Empty,
  ErrorNote,
  Loading,
  StatusPill,
  formatPoints,
  relativeTime,
} from "@/components/primitives";
import {
  BulkBar,
  RUN_BULK_ACTIONS,
  useSelection,
} from "@/components/panels/bulk-bar";
import { RunActionsMenu } from "@/components/panels/run-actions-menu";
import type { LabeledRun } from "./types";
import { useShortcuts } from "@/components/ui/shortcuts";

const STATUSES = [
  { value: "", label: "All" },
  { value: "completed", label: "Completed" },
  { value: "needs_review", label: "Held" },
  { value: "running", label: "Running" },
  { value: "failed", label: "Failed" },
  { value: "pending", label: "Pending" },
  { value: "detecting", label: "Detecting" },
  { value: "aggregating", label: "Aggregating" },
  { value: "cancelled", label: "Cancelled" },
];

export default function RunsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Runs />
    </Suspense>
  );
}

function Runs() {
  const params = useSearchParams();
  const router = useRouter();
  const { can, me } = useCohortAccess();
  const canManage = can("run.execute") || can("run.override");
  const staff = can("run.read");
  const canReadNames = can("submission.read");
  const bulkActions = RUN_BULK_ACTIONS.filter(({ id }) =>
    id === "release" ? can("run.override") : can("run.execute"),
  );
  const [query, setQuery] = useState("");
  const term = useSearchTerm(query);
  const status = params.get("status") ?? "";
  const sort = params.get("ordering") || "-created_at";
  const current = Number(params.get("page"));
  const page = Number.isSafeInteger(current) && current > 0 ? current : 1;
  const pageSize = me?.console?.runs_per_page ?? 50;
  const filters = new URLSearchParams({ ordering: sort + ",-id" });
  if (status) filters.set("status", status);
  if (term) filters.set("search", term);
  if (pageSize !== 50) filters.set("page_size", String(pageSize));
  if (page > 1) filters.set("page", String(page));

  const { data, error, isLoading, mutate } = useSWR<Paginated<LabeledRun>>(
    `/runs/?${filters}`,
    fetcher,
    { refreshInterval: 15_000 },
  );

  const rows = data?.results ?? [];
  const selection = useSelection(rows);

  useShortcuts(
    canManage
      ? [
          {
            keys: "a",
            label: "Select every run on this page",
            group: "Runs",
            run: selection.toggleAll,
          },
          {
            keys: "escape",
            label: "Clear the selection",
            group: "Runs",
            run: selection.clear,
          },
        ]
      : [],
  );

  function change(key: string, value: string) {
    selection.clear();
    const next = new URLSearchParams(params.toString());
    next.delete("page");
    if (value) next.set(key, value);
    else next.delete(key);
    router.replace(next.size ? `/runs?${next}` : "/runs", { scroll: false });
  }

  return (
    <div className="space-y-5">
      <SceneHeader
        scene="trace"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Runs{" "}
            {data && <span className="text-ink-faint">({data.count})</span>}
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            {staff
              ? "Track grading progress and inspect the evidence behind each score."
              : "Open a released grade to see your score."}
          </p>
        </div>
        {staff && (
          <div className="flex flex-wrap gap-2">
            <TransferLink dataset="grades" />
            <TransferLink dataset="reports" />
            <Link href="/review" className={actionLink}>
              <Icon name="review" size={16} />
              Review held grades
            </Link>
          </div>
        )}
      </SceneHeader>

      <div className="flex flex-wrap items-center gap-2">
        <SearchBox
          label="Search runs"
          hint={
            canReadNames
              ? "Learner, assignment or run ID"
              : "Run or submission ID"
          }
          value={query}
          onChange={(value) => {
            selection.clear();
            setQuery(value);
            if (page > 1) change("page", "");
          }}
        />
        {staff && (
          <select
            aria-label="Run status"
            className={filterStyle}
            value={status}
            onChange={(event) => change("status", event.target.value)}
          >
            {STATUSES.map((option) => (
              <option key={option.value} value={option.value}>
                {option.value ? option.label : "All statuses"}
              </option>
            ))}
          </select>
        )}
        <select
          aria-label="Sort runs"
          className={filterStyle}
          value={sort}
          onChange={(event) => change("ordering", event.target.value)}
        >
          <option value="-created_at">Newest first</option>
          <option value="created_at">Oldest first</option>
          {staff && <option value="-total_cost_usd">Highest cost</option>}
        </select>
        {(query || status) && (
          <button
            type="button"
            className="p-2 text-sm text-accent hover:underline"
            onClick={() => {
              setQuery("");
              change("status", "");
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      <Card flush>
        {error ? (
          <ErrorNote error={error} />
        ) : isLoading || !data ? (
          <Loading label="Loading runs" />
        ) : rows.length === 0 ? (
          <div className="panel">
            <Empty>
              {query || status
                ? "No runs match these filters."
                : staff
                  ? "No runs yet."
                  : "No grades have been released yet."}
            </Empty>
          </div>
        ) : (
          <>
            <ul
              className="panel divide-y divide-line md:hidden"
              aria-label="Grading runs"
            >
              {rows.map((run) => (
                <li
                  key={run.id}
                  className={
                    selection.isSelected(run.id) ? "bg-accent-soft p-3" : "p-3"
                  }
                >
                  <div className="flex items-center gap-3">
                    {canManage && (
                      <input
                        type="checkbox"
                        aria-label={`Select run ${run.id.slice(0, 8)}`}
                        checked={selection.isSelected(run.id)}
                        onChange={() => selection.toggle(run.id)}
                        className="size-4 accent-[rgb(var(--accent))]"
                      />
                    )}
                    <Link
                      href={`/runs/${run.id}`}
                      className="min-w-0 flex-1 space-y-2"
                    >
                      {canReadNames && (
                        <span className="block [overflow-wrap:anywhere]">
                          <span className="block text-sm font-semibold">
                            {run.learner_name || "Anonymous"}
                          </span>
                          <span className="block text-xs text-ink-muted">
                            {run.assignment_title}
                          </span>
                        </span>
                      )}
                      <span className="flex flex-wrap items-center justify-between gap-1">
                        <span className="font-mono text-xs font-medium text-accent">
                          {run.id.slice(0, 8)}
                        </span>
                        <StatusPill status={run.status} />
                      </span>
                      <span className="flex flex-wrap items-baseline justify-between gap-x-2">
                        <strong className="text-[15px] tabular-nums">
                          {run.grade
                            ? `${formatPoints(run.grade.total_points, run.grade.max_points)} · ${run.grade.letter}`
                            : `${run.progress.done} / ${run.progress.total} steps`}
                        </strong>
                        <span className="text-xs text-ink-muted">
                          {relativeTime(run.created_at)}
                        </span>
                      </span>
                    </Link>
                    {canManage && (
                      <RunActionsMenu run={run} onChanged={() => mutate()} />
                    )}
                  </div>
                </li>
              ))}
            </ul>
            <div className="panel hidden overflow-x-auto md:block">
              <table className="w-full text-[13px]">
                <thead>
                  <tr className="border-b border-line text-left">
                    {canManage && (
                      <th className="w-9 ps-3">
                        <input
                          type="checkbox"
                          aria-label="Select every run on this page"
                          checked={selection.allSelected}
                          ref={(node) => {
                            if (node)
                              node.indeterminate = selection.someSelected;
                          }}
                          onChange={selection.toggleAll}
                          className="h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
                        />
                      </th>
                    )}
                    {canReadNames && (
                      <th className="label px-3 py-2.5 font-semibold">
                        Learner &amp; assignment
                      </th>
                    )}
                    <th className="label px-3 py-2.5 font-semibold">Status</th>
                    <th className="label px-3 py-2.5 font-semibold">Run</th>
                    <th className="label px-3 py-2.5 text-right font-semibold">
                      Score
                    </th>
                    <th className="label px-3 py-2.5 text-right font-semibold">
                      Grade
                    </th>
                    <th className="label w-36 px-3 py-2.5 font-semibold">
                      Confidence
                    </th>
                    {staff && (
                      <th className="label px-3 py-2.5 text-right font-semibold">
                        Cost
                      </th>
                    )}
                    <th className="label px-3 py-2.5 text-right font-semibold">
                      When
                    </th>
                    {canManage && (
                      <th className="w-10">
                        <span className="sr-only">Actions</span>
                      </th>
                    )}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((run) => (
                    <tr
                      key={run.id}
                      className={
                        selection.isSelected(run.id)
                          ? "bg-accent/[0.07]"
                          : "transition-colors hover:bg-surface-muted"
                      }
                    >
                      {canManage && (
                        <td className="ps-3">
                          <input
                            type="checkbox"
                            aria-label={`Select run ${run.id.slice(0, 8)}`}
                            checked={selection.isSelected(run.id)}
                            onChange={() => selection.toggle(run.id)}
                            className="h-3.5 w-3.5 rounded accent-[rgb(var(--accent))]"
                          />
                        </td>
                      )}
                      {canReadNames && (
                        <td className="max-w-[19rem] px-3 py-3">
                          <Link
                            href={`/runs/${run.id}`}
                            className="flex min-w-[11rem] items-center gap-3 hover:text-accent"
                          >
                            <Initials name={run.learner_name || "?"} />
                            <span className="min-w-0">
                              <span className="block truncate font-semibold">
                                {run.learner_name || "Anonymous"}
                              </span>
                              <span className="mt-0.5 block truncate text-xs text-ink-muted">
                                {run.assignment_title}
                              </span>
                            </span>
                          </Link>
                        </td>
                      )}
                      <td className="px-3 py-2.5">
                        <StatusPill status={run.status} />
                        {run.grade?.released_at && (
                          <span className="mt-1 block text-[11px] text-ink-muted">
                            Released
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5">
                        <Link
                          href={`/runs/${run.id}`}
                          className="font-mono text-[12px] text-accent hover:underline"
                        >
                          {run.id.slice(0, 8)}
                        </Link>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        {run.grade
                          ? formatPoints(
                              run.grade.total_points,
                              run.grade.max_points,
                            )
                          : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right font-medium">
                        {run.grade?.letter ?? "—"}
                      </td>
                      <td className="w-36 px-3 py-2.5">
                        {run.grade ? (
                          <ConfidenceBar value={run.grade.confidence} />
                        ) : (
                          <span className="text-[12px] text-ink-faint">
                            {run.progress.done}/{run.progress.total}
                          </span>
                        )}
                      </td>
                      {staff && (
                        <td className="px-3 py-2.5 text-right font-mono text-[12px] tabular-nums text-ink-muted">
                          ${Number(run.total_cost_usd).toFixed(3)}
                        </td>
                      )}
                      <td className="px-3 py-2.5 text-right text-[12px] text-ink-faint">
                        {relativeTime(run.created_at)}
                      </td>
                      {canManage && (
                        <td className="pe-3">
                          <RunActionsMenu
                            run={run}
                            onChanged={() => mutate()}
                          />
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {data && (data.next || data.previous) && (
        <nav
          aria-label="Run pages"
          className="flex items-center justify-between gap-2 text-[13px]"
        >
          {data.previous ? (
            <Link
              className="rounded-md border border-line px-3 py-2 hover:bg-surface-muted"
              href={{
                pathname: "/runs",
                query: {
                  ...Object.fromEntries(params.entries()),
                  page: page - 1,
                },
              }}
            >
              Previous
            </Link>
          ) : (
            <span />
          )}
          <span>
            Page {page} of {Math.ceil(data.count / pageSize)}
          </span>
          {data.next ? (
            <Link
              className="rounded-md border border-line px-3 py-2 hover:bg-surface-muted"
              href={{
                pathname: "/runs",
                query: {
                  ...Object.fromEntries(params.entries()),
                  page: page + 1,
                },
              }}
            >
              Next
            </Link>
          ) : (
            <span />
          )}
        </nav>
      )}
      <BulkBar
        selected={canManage ? selection.selected : []}
        actions={bulkActions}
        onClear={selection.clear}
        onDone={() => mutate()}
      />
    </div>
  );
}
