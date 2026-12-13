"use client";

import { useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import {
  Activity,
  ArrowUpRight,
  ChartColumn,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Clock3,
  Cpu,
  History,
  ListTree,
  RefreshCw,
} from "lucide-react";
import { ExtensionHeader } from "@/components/extension-header";
import { Button, SelectInput } from "@/components/panels/form";
import {
  ChartWithTable,
  Legend,
  StackedBar,
  TimeSeries,
  seriesColor,
} from "@/components/charts";
import { StepTrace, WorkerTable } from "@/components/panels/run-steps";
import { RunActions } from "@/components/panels/run-actions";
import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  StatusPill,
  relativeTime,
} from "@/components/primitives";
import { Notice } from "@/components/notice";
import {
  ApiError,
  fetcher,
  type Me,
  type Paginated,
  type Stats,
  type TenantOverview,
} from "@/lib/api";
import { RUNNING_STATUSES, type StepRow } from "@/lib/panels";
import type { LabeledRun } from "../runs/types";
import { useSnapshot, RequestIssue, type Snapshot } from "./queue-data";
import styles from "./queue.module.css";

const SAMPLE = 12;
const PER_PAGE = 100;
type Runs = Paginated<LabeledRun>;

function terminal(run: LabeledRun) {
  return ["completed", "cancelled", "failed", "needs_review"].includes(
    run.status,
  );
}

function label(run: LabeledRun) {
  return (
    [run.assignment_title, run.learner_name].filter(Boolean).join(" · ") ||
    "Run " + run.id.slice(0, 8)
  );
}

async function readActive(path: string) {
  const result = await fetcher<Runs>(path);
  if (
    result.results.some(
      (item) => !RUNNING_STATUSES.some((status) => item.status === status),
    )
  ) {
    throw new Error(
      "The server returned finished runs in the active queue. Check the API version.",
    );
  }
  return result;
}

async function readSample(runs: LabeledRun[]) {
  const items: { step: StepRow; run: LabeledRun }[] = [];
  let missing = 0;
  for (let start = 0; start < runs.length; start += 3) {
    const batch = runs.slice(start, start + 3);
    const results = await Promise.allSettled(
      batch.map((run) => fetcher<StepRow[]>("/runs/" + run.id + "/steps/")),
    );
    for (const [index, response] of results.entries()) {
      if (response.status === "fulfilled") {
        for (const step of response.value)
          items.push({ step, run: batch[index] });
      } else {
        const error = response.reason;
        if (error instanceof ApiError && [401, 403, 429].includes(error.status))
          throw error;
        if (++missing === runs.length) throw error;
      }
    }
  }
  return { items, missing };
}

export default function QueuePage() {
  const me = useSWR<Me>("/me/", fetcher);
  if (me.error)
    return <ErrorNote error={me.error} onRetry={() => void me.mutate()} />;
  if (!me.data) return <Loading label="Checking workspace access" />;
  const permissions = me.data.permissions ?? me.data.scopes ?? [];
  const can = (scope: string) =>
    permissions.includes("*") || permissions.includes(scope);
  if (!can("run.read"))
    return (
      <Notice title="Worker queue access is restricted" tone="warning">
        Ask a workspace manager for permission to read grading runs.{" "}
        {can("run.read_own") && (
          <Link href="/runs" className="underline">
            View your released grades
          </Link>
        )}
      </Notice>
    );
  const tenant = JSON.stringify([
    me.data.active_tenant,
    me.data.kind,
    me.data.name,
    can("submission.read"),
  ]);
  return (
    <Queue key={tenant} tenant={tenant} analytics={can("analytics.read")} />
  );
}

function Queue({ tenant, analytics }: { tenant: string; analytics: boolean }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [interval, setIntervalSeconds] = useState(3);
  const [page, setPage] = useState(1);
  const [inspect, setInspect] = useState(false);
  const activePath =
    "/runs/?active=true&ordering=created_at&page_size=" +
    PER_PAGE +
    (page > 1 ? "&page=" + page : "");
  const active = useSnapshot(tenant, activePath, interval, () =>
    readActive(activePath),
  );
  const recent = useSnapshot<Runs>(
    tenant,
    "/runs/?ordering=-created_at",
    interval ? 15 : 0,
  );
  const stats = useSnapshot<Stats>(
    tenant,
    analytics ? "/stats/" : null,
    interval ? 15 : 0,
  );
  const overview = useSnapshot<TenantOverview>(
    tenant,
    analytics ? "/analytics/" : null,
    interval ? 60 : 0,
  );

  const current = active.data?.results ?? [];
  const latest = recent.data?.results ?? [];
  const options = new Map(
    (active.error ? [...current, ...latest] : [...latest, ...current]).map(
      (run) => [run.id, run],
    ),
  );
  const picked = selected ? options.get(selected) : null;
  const linked = useSnapshot<LabeledRun>(
    tenant,
    selected && !picked ? "/runs/" + selected + "/" : null,
    interval ? 15 : 0,
  );
  const run = selected
    ? (picked ?? linked.data)
    : (current[0] ?? (active.data || active.error ? latest[0] : undefined));
  const trace = useSnapshot<StepRow[]>(
    tenant,
    run ? "/runs/" + run.id + "/steps/" : null,
    run && !terminal(run) ? interval : 0,
    undefined,
    run && terminal(run) ? "terminal" : "active",
  );

  const sampled = latest.slice(0, SAMPLE);
  const sample = useSnapshot(
    tenant,
    inspect && sampled.length
      ? "workers:" +
          sampled.map((item) => item.id + "-" + item.status).join(",")
      : null,
    interval && sampled.some((item) => !terminal(item)) ? 30 : 0,
    () => readSample(sampled),
  );
  const failed = latest.filter(
    (row) => row.status === "failed" || row.status === "cancelled",
  );
  const failedSteps =
    sample.data?.items.filter(
      ({ step }) => step.status === "failed" || step.error,
    ) ?? [];
  const timed =
    sample.data?.items
      .map(({ step }) => step)
      .filter(
        (s) =>
          s.cache_hit || ["cached", "failed", "succeeded"].includes(s.status),
      ) ?? [];
  const executed = timed.filter(
    (step) => !step.cache_hit && step.status !== "cached",
  ).length;

  function refresh() {
    for (const resource of [
      active,
      recent,
      stats,
      overview,
      sample,
      trace,
      linked,
    ])
      resource.retry();
  }
  function choose(id: string) {
    setSelected(id);
    document.getElementById("queue-trace")?.focus();
  }

  return (
    <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene="queue"
        title="Queue and operations"
        actions={
          <>
            <div className="min-w-0 max-w-full">
              <SelectInput
                aria-label="Refresh active runs"
                value={interval}
                onChange={(event) => {
                  if (!interval) refresh();
                  setIntervalSeconds(Number(event.target.value));
                }}
              >
                <option value={3}>Every 3 seconds</option>
                <option value={10}>Every 10 seconds</option>
                <option value={30}>Every 30 seconds</option>
                <option value={0}>Pause updates</option>
              </SelectInput>
            </div>
            <Button
              onClick={refresh}
              disabled={active.busy}
              aria-busy={active.busy}
            >
              <RefreshCw
                size={15}
                aria-hidden
                className={active.busy ? "motion-safe:animate-spin" : ""}
              />
              Refresh
            </Button>
            <Link href="/docs/troubleshooting#queue" className={styles.link}>
              Troubleshoot a delay <ArrowUpRight size={15} aria-hidden />
            </Link>
          </>
        }
      >
        Select a run to inspect its steps, check failures or open its results.
      </ExtensionHeader>

      <Card
        title={
          <span className={styles.heading}>
            <Activity size={18} aria-hidden /> In flight
            {active.data && (
              <span className={styles.count}>
                {active.data.count.toLocaleString()}
              </span>
            )}
          </span>
        }
        subtitle={
          active.data?.count
            ? "Oldest first · " +
              ((page - 1) * PER_PAGE + 1) +
              "–" +
              ((page - 1) * PER_PAGE + current.length) +
              " of " +
              active.data.count.toLocaleString()
            : undefined
        }
        action={
          <span className="inline-flex items-center gap-2 text-xs text-ink-muted">
            <Clock3 size={14} aria-hidden />
            {!interval
              ? "Updates paused"
              : active.error
                ? "Update unavailable"
                : active.at
                  ? "Updated " + active.at
                  : "Checking queue…"}
          </span>
        }
      >
        <div className="space-y-3">
          <RequestIssue snapshot={active} name="active runs" />
          {!active.data ? (
            active.error ? (
              page > 1 && (
                <Button onClick={() => setPage(1)}>
                  Back to the first page
                </Button>
              )
            ) : (
              <Loading label="Checking active runs" />
            )
          ) : current.length ? (
            <ul aria-label="Active runs" className={styles.active}>
              {current.map((item) => (
                <li key={item.id} data-selected={run?.id === item.id}>
                  <div className="min-w-0">
                    <button
                      type="button"
                      className={styles.pick}
                      title="Inspect step trace"
                      aria-controls="queue-trace"
                      onClick={() => choose(item.id)}
                    >
                      <span>{label(item)}</span>
                      {(item.assignment_title || item.learner_name) && (
                        <code>{item.id.slice(0, 8)}</code>
                      )}
                    </button>
                    <time
                      dateTime={item.created_at}
                      title={new Date(item.created_at).toLocaleString()}
                    >
                      Submitted {relativeTime(item.created_at)}
                    </time>
                  </div>
                  <div>
                    {item.awaiting_dispatch ? (
                      <span className="text-xs font-medium text-warn">
                        Awaiting dispatch
                      </span>
                    ) : (
                      <StatusPill status={item.status} />
                    )}
                  </div>
                  <div className={styles.progress}>
                    {item.progress.total ? (
                      <>
                        <progress
                          max={item.progress.total}
                          value={item.progress.done}
                          aria-label={
                            "Completed steps for " + item.id.slice(0, 8)
                          }
                        />
                        <span>
                          {item.progress.done}/{item.progress.total} steps
                        </span>
                      </>
                    ) : (
                      <span>No steps scheduled yet</span>
                    )}
                  </div>
                  <Link
                    className={styles.link}
                    href={"/runs/" + item.id}
                    aria-label={"Open run " + item.id.slice(0, 8)}
                  >
                    Open <ArrowUpRight size={15} aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            !active.error && (
              <div className="flex flex-wrap items-center justify-between gap-3 py-1 text-sm">
                <p className="flex items-center gap-2 text-ink-muted">
                  <CheckCircle2
                    className="shrink-0 text-ok"
                    size={17}
                    aria-hidden
                  />
                  No runs queued or in progress.
                </p>
                <Link href="/runs" className={styles.link}>
                  View all runs <ArrowUpRight size={15} aria-hidden />
                </Link>
              </div>
            )
          )}
          {active.data && (page > 1 || active.data.next) && (
            <nav
              aria-label="Active run pages"
              className="flex flex-wrap items-center justify-end gap-3 text-sm"
            >
              <Button
                disabled={page === 1 || active.busy}
                onClick={() => setPage(page - 1)}
              >
                <ChevronLeft size={15} aria-hidden /> Previous
              </Button>
              Page {page}
              <Button
                disabled={!active.data.next || active.busy}
                onClick={() => setPage(page + 1)}
              >
                Next <ChevronRight size={15} aria-hidden />
              </Button>
            </nav>
          )}
        </div>
      </Card>

      <RequestIssue snapshot={recent} name="recent runs" />
      <div id="queue-trace" tabIndex={-1} className="scroll-mt-20 rounded-lg">
        <Card
          title={
            <span className={styles.heading}>
              <ListTree size={18} aria-hidden /> Step trace
            </span>
          }
          subtitle={run ? label(run) : "Choose a run to inspect its steps"}
          action={
            <SelectInput
              aria-label="Run to trace"
              className="max-w-full sm:max-w-xs"
              disabled={!options.size && !linked.data}
              value={run?.id ?? ""}
              onChange={(event) => setSelected(event.target.value)}
            >
              {!run && (
                <option value="" disabled>
                  Choose a run
                </option>
              )}
              {[
                ...(linked.data && !picked ? [linked.data] : []),
                ...options.values(),
              ].map((item) => (
                <option key={item.id} value={item.id}>
                  {item.id.slice(0, 8)} · {item.status.replaceAll("_", " ")} ·{" "}
                  {relativeTime(item.created_at)}
                </option>
              ))}
            </SelectInput>
          }
        >
          <div className="min-w-0 space-y-4">
            <RequestIssue snapshot={linked} name="the selected run" />
            <RequestIssue snapshot={trace} name="this step trace" />
            {run ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                  <Link className={styles.link} href={"/runs/" + run.id}>
                    Open run {run.id.slice(0, 8)}{" "}
                    <ArrowUpRight aria-hidden size={15} />
                  </Link>
                  {run.started_at && (
                    <span className="text-ink-muted">
                      Started {relativeTime(run.started_at)}
                    </span>
                  )}
                </div>
                {run.awaiting_dispatch && (
                  <Notice tone="warning" title="Waiting for the grading queue">
                    The run was saved and is waiting for dispatch. Check the
                    broker and the dispatch worker.
                  </Notice>
                )}
                {trace.data ? (
                  <div className={styles.trace}>
                    <StepTrace steps={trace.data} />
                  </div>
                ) : (
                  !trace.error && <Loading label="Reading the step trace" />
                )}
                <RunActions key={run.id} run={run} onChanged={refresh} />
              </>
            ) : linked.error ? (
              <Button onClick={() => setSelected(null)}>
                Return to the latest run
              </Button>
            ) : selected || recent.busy || active.busy ? (
              <Loading label="Finding a run" />
            ) : (
              <Empty>
                {recent.error || active.error
                  ? "Retry the unavailable run list to select a trace."
                  : "No runs to trace."}
              </Empty>
            )}
          </div>
        </Card>
      </div>

      <Card
        title={
          <span className={styles.heading}>
            <CircleAlert size={18} aria-hidden /> Failures
          </span>
        }
        subtitle={
          recent.data
            ? "Failed or cancelled runs among the latest " +
              latest.length +
              " runs"
            : "Recent failed or cancelled runs"
        }
        action={
          <Link href="/runs?status=failed" className={styles.link}>
            All failed runs <ArrowUpRight size={15} aria-hidden />
          </Link>
        }
      >
        <div className="space-y-3 text-sm">
          {failed.length ? (
            <ul className="divide-y divide-line">
              {failed.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center gap-3 py-2"
                >
                  <StatusPill status={item.status} />
                  <button
                    type="button"
                    className={styles.pick}
                    aria-controls="queue-trace"
                    onClick={() => choose(item.id)}
                  >
                    {label(item)}
                  </button>
                  <Link href={"/runs/" + item.id} className={styles.link}>
                    {item.id.slice(0, 8)} <ArrowUpRight size={14} aria-hidden />
                  </Link>
                  <span className="ms-auto text-xs text-ink-muted">
                    {relativeTime(item.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-ink-muted">
              {recent.error
                ? "The latest failure count is unavailable."
                : !recent.data
                  ? "Checking recent runs…"
                  : !latest.length
                    ? "No runs have been recorded."
                    : "No failed or cancelled runs in this group."}
            </p>
          )}
          {failedSteps.length > 0 && (
            <ul className="space-y-2">
              {failedSteps.slice(0, SAMPLE).map(({ step, run: owner }) => (
                <li
                  key={step.id}
                  className="border-s-2 border-bad ps-3 text-[13px]"
                >
                  <button
                    type="button"
                    className={styles.pick}
                    onClick={() => choose(owner.id)}
                  >
                    {owner.id.slice(0, 8)} · {step.label}
                  </button>
                  <p className="text-bad">{step.error || step.status}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>

      <Card
        title={
          <span className={styles.heading}>
            <Cpu size={18} aria-hidden /> Worker performance
          </span>
        }
        subtitle={
          sampled.length
            ? "Timing, retries and step errors for the latest " +
              sampled.length +
              " runs"
            : "Timing, retries and step errors"
        }
        action={
          sampled.length > 0 && (
            <Button
              aria-expanded={inspect}
              aria-controls="worker-performance"
              onClick={() => setInspect(!inspect)}
            >
              {inspect ? "Hide worker performance" : "Load worker performance"}
            </Button>
          )
        }
      >
        <div
          id="worker-performance"
          className="space-y-3 text-sm text-ink-muted"
        >
          {!sampled.length ? (
            recent.error ? (
              "Worker timings are unavailable until recent runs can be loaded."
            ) : recent.data ? (
              "No runs yet."
            ) : (
              "Checking recent runs…"
            )
          ) : !inspect ? (
            "Load recent step traces to compare workers and inspect step errors."
          ) : (
            <>
              <RequestIssue snapshot={sample} name="worker performance" />
              {sample.data ? (
                <>
                  {sample.data.missing > 0 && (
                    <Notice tone="warning">
                      {sample.data.missing} traces were unavailable. Refresh to
                      retry.
                    </Notice>
                  )}
                  {timed.length ? (
                    <>
                      <p>
                        {executed} of {timed.length} finished steps ran without
                        cached results
                        {" · "}
                        {Math.round((100 * executed) / timed.length)}% executed.
                      </p>
                      <div
                        role="region"
                        aria-label="Worker performance"
                        tabIndex={0}
                        className={styles.workers}
                      >
                        <WorkerTable steps={timed} />
                      </div>
                    </>
                  ) : (
                    <p>No finished steps in the available traces.</p>
                  )}
                </>
              ) : (
                !sample.error && <Loading label="Reading step traces" />
              )}
            </>
          )}
        </div>
      </Card>

      {analytics && <Analytics stats={stats} overview={overview} />}
    </div>
  );
}

function Analytics({
  stats,
  overview,
}: {
  stats: Snapshot<Stats>;
  overview: Snapshot<TenantOverview>;
}) {
  const mix = Object.entries(stats.data?.runs_by_status ?? {})
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([key, count], index) => ({
      key,
      label: key.replaceAll("_", " ") + " " + count.toLocaleString(),
      value: count,
      color: seriesColor(index),
    }));
  return (
    <div className="grid min-w-0 grid-cols-1 gap-4 lg:grid-cols-2">
      <Card
        title={
          <span className={styles.heading}>
            <ChartColumn size={18} aria-hidden /> Run volume
          </span>
        }
        subtitle="Runs created each day"
        className={styles.chart}
      >
        <RequestIssue snapshot={overview} name="run volume" />
        {overview.data ? (
          <ChartWithTable
            columns={["Day", "Runs", "Cost", "Escalated"]}
            caption="Runs, cost and escalations per day"
            rows={overview.data.daily.map((day) => [
              day.date,
              day.runs,
              "$" + day.cost_usd.toFixed(2),
              day.escalated,
            ])}
          >
            <TimeSeries
              name="Runs created each day"
              scale="integer"
              view="bars"
              points={overview.data.daily.map((day) => ({
                label: day.date,
                value: day.runs,
              }))}
              format={(value) => value + (value === 1 ? " run" : " runs")}
            />
          </ChartWithTable>
        ) : (
          !overview.error && <Loading label="Reading run volume" />
        )}
      </Card>
      <Card
        title={
          <span className={styles.heading}>
            <History size={18} aria-hidden /> Status mix
          </span>
        }
        subtitle="All runs in this workspace"
        className={styles.chart}
      >
        <RequestIssue snapshot={stats} name="workspace totals" />
        {stats.data ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
              <span>
                {stats.data.runs.toLocaleString()} runs ·{" "}
                {stats.data.submissions.toLocaleString()} submissions
              </span>
              <Link href="/review" className={styles.link}>
                {stats.data.awaiting_review.toLocaleString()} awaiting review
                <ArrowUpRight size={14} aria-hidden />
              </Link>
            </div>
            {mix.length ? (
              <ChartWithTable
                columns={["Status", "Runs"]}
                caption="Runs by status"
                rows={mix.map((item) => [
                  item.key.replaceAll("_", " "),
                  item.value,
                ])}
              >
                <div className="space-y-4">
                  <StackedBar segments={mix} height={26} />
                  <Legend items={mix} />
                </div>
              </ChartWithTable>
            ) : (
              !stats.error && <Empty>No runs yet.</Empty>
            )}
          </div>
        ) : (
          !stats.error && <Loading label="Reading workspace totals" />
        )}
      </Card>
    </div>
  );
}
