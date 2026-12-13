"use client";

import Link from "next/link";
import { TransferLink } from "../exports/transfer-link";
import { useState } from "react";
import useSWR from "swr";
import { ListChecks } from "lucide-react";
import { canGradeCollected } from "../grade/collected";

import {
  actionLink,
  filterStyle,
  Pager,
  SearchBox,
  useCohortAccess,
  useSearchTerm,
} from "@/components/cohort-controls";
import { SceneHeader } from "@/components/extension-header";
import { Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Assignment, type Paginated } from "@/lib/api";

export default function AssignmentsPage() {
  const { can } = useCohortAccess();
  const [query, setQuery] = useState("");
  const [schedule, setSchedule] = useState("");
  const [order, setOrder] = useState("title");
  const [page, setPage] = useState(1);
  const term = useSearchTerm(query);
  const params = new URLSearchParams({
    ordering: order + ",id",
    page: String(page),
  });
  if (term) params.set("search", term);
  if (schedule) params.set("schedule", schedule);
  const { data, error, isLoading } = useSWR<Paginated<Assignment>>(
    `/assignments/?${params}`,
    fetcher,
  );
  const filtered = Boolean(term || schedule);

  return (
    <div className="space-y-5">
      <SceneHeader
        scene="files"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Assignments</h1>
          <p className="mt-1 text-sm text-ink-muted">
            Open an assignment to review its instructions, deadlines and
            submissions.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <TransferLink dataset="assignments" />
          {can("rubric.write") && (
            <Link className={actionLink} href="/settings/assignments">
              Manage assignments
            </Link>
          )}
          {canGradeCollected(can) && (
            <Link className={actionLink} href="/grade">
              <ListChecks size={16} aria-hidden /> Grade a solution
            </Link>
          )}
        </div>
      </SceneHeader>
      <div className="flex flex-wrap items-center gap-2">
        <SearchBox
          label="Search assignments"
          hint="Find a title or assignment code"
          value={query}
          onChange={(value) => {
            setQuery(value);
            setPage(1);
          }}
        />
        <select
          aria-label="Filter assignments"
          className={filterStyle}
          value={schedule}
          onChange={(event) => {
            setSchedule(event.target.value);
            setPage(1);
            if (event.target.value === "upcoming") setOrder("due_at");
          }}
        >
          <option value="">All assignments</option>
          <option value="upcoming">Upcoming</option>
          <option value="past">Past deadline</option>
          <option value="undated">No deadline</option>
          <option value="unassigned">No default rubric</option>
        </select>
        <select
          aria-label="Sort assignments"
          className={filterStyle}
          value={order}
          onChange={(event) => {
            setOrder(event.target.value);
            setPage(1);
          }}
        >
          <option value="title">Title A–Z</option>
          <option value="due_at">Earliest deadline</option>
          <option value="-due_at">Latest deadline</option>
        </select>
        {filtered && (
          <button
            type="button"
            className="px-2 text-sm text-accent hover:underline"
            onClick={() => {
              setSchedule("");
              setQuery("");
              setPage(1);
            }}
          >
            Clear filters
          </button>
        )}
      </div>

      {error ? (
        <ErrorNote error={error} />
      ) : isLoading || !data ? (
        <Loading label="Loading assignments" />
      ) : (
        <section className="panel">
          <h2
            aria-live="polite"
            className="label border-b border-line px-4 py-3"
          >
            {data.count} assignment{data.count === 1 ? "" : "s"}
          </h2>
          {data.results.length === 0 ? (
            <Empty>
              {filtered
                ? "No assignments match. Clear the filters or try a different title."
                : can("rubric.write")
                  ? "No assignments yet. Open Manage assignments to create one."
                  : "This workspace has no assignments yet."}
            </Empty>
          ) : (
            <ul className="divide-y divide-line">
              {data.results.map((row) => {
                const due = row.due_at ? new Date(row.due_at) : null;
                const past = due && due.getTime() < Date.now();
                return (
                  <li
                    key={row.id}
                    className="flex items-start gap-4 px-4 py-4 hover:bg-surface-muted"
                  >
                    <div
                      aria-hidden
                      className="hidden w-14 shrink-0 overflow-hidden rounded-lg border border-line text-center sm:block"
                    >
                      <div className="bg-accent-soft py-1 text-[11px] font-semibold uppercase text-accent">
                        {due
                          ? due.toLocaleString(undefined, { month: "short" })
                          : "Open"}
                      </div>
                      <div className="py-1 text-lg font-semibold tabular-nums">
                        {due?.getDate() ?? "–"}
                      </div>
                    </div>
                    <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                        <Link
                          href={`/assignments/${row.id}`}
                          className="font-semibold text-ink hover:text-accent hover:underline"
                        >
                          {row.title}
                        </Link>
                        <code className="text-xs text-ink-muted">
                          {row.slug}
                        </code>
                      </div>
                      {row.description && (
                        <p className="mt-1 line-clamp-2 text-[13px] text-ink-muted">
                          {row.description}
                        </p>
                      )}
                      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 text-xs text-ink-muted">
                        <span>
                          {due
                            ? `${past ? "Was due" : "Due"} ${due.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`
                            : "No deadline"}
                        </span>
                        {!row.default_rubric && (
                          <span className="rounded bg-warn-soft px-2 py-0.5 text-warn">
                            No default rubric
                          </span>
                        )}
                        {can("submission.read") && (
                          <Link
                            href={`/submissions?assignment=${row.id}`}
                            className="font-medium text-accent hover:underline"
                          >
                            View submissions
                          </Link>
                        )}
                        {canGradeCollected(can) && (
                          <Link
                            href={`/grade?assignment=${row.id}&from=submissions`}
                            className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline"
                            aria-label={`Grade existing work for ${row.title}`}
                          >
                            <ListChecks size={15} aria-hidden /> Grade existing
                            work
                          </Link>
                        )}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
          {(data.next || data.previous) && (
            <div className="border-t border-line px-4 pb-3">
              <Pager
                data={data}
                page={page}
                onChange={setPage}
                label="Assignment pages"
              />
            </div>
          )}
        </section>
      )}
    </div>
  );
}
