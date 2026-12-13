"use client";

import Link from "next/link";
import dynamic from "next/dynamic";
import { useState, type ReactNode } from "react";
import useSWR from "swr";
import { ChartWithTable, Histogram, useFormatters } from "./charts";
import { OnboardingChecklist } from "./panels/onboarding";
import { Card, ErrorNote, Loading } from "./primitives";
import { Dialog } from "./ui/dialog";
import { Button } from "./panels/form";
import { Icon } from "./icon";
import { Desk } from "./desk";
import { canGradeWork, Initials, useCohortAccess } from "./cohort-controls";
import { useWorkspaceView } from "./workspace-view";
import type { LabeledRun } from "@/app/runs/types";
import {
  fetcher,
  type Paginated,
  type ReviewItem,
  type Stats,
  type TenantOverview,
} from "@/lib/api";

const Activity = dynamic(() => import("./activity"), {
  loading: () => <Loading label="Opening charts" />,
});
const titles = {
  overview: "Summary metrics",
  review: "Awaiting review",
  scores: "Score distribution",
  activity: "Grading activity",
  totals: "Workspace totals",
};
type Section = keyof typeof titles;
const defaults = {
  order: Object.keys(titles) as Section[],
  hidden: [] as Section[],
  art: true,
  count: 4,
  days: 14,
};
function readLayout(raw: unknown) {
  if (!raw || typeof raw !== "object") return defaults;
  const data = raw as Partial<typeof defaults>;
  const valid = (key: Section) => Object.hasOwn(titles, key);
  return {
    order: Array.isArray(data.order)
      ? Array.from(new Set([...data.order.filter(valid), ...defaults.order]))
      : defaults.order,
    hidden: Array.isArray(data.hidden) ? data.hidden.filter(valid) : [],
    art: data.art !== false,
    count: [3, 4, 6, 10].includes(data.count ?? 0)
      ? data.count!
      : defaults.count,
    days: [7, 14, 30].includes(data.days ?? 0) ? data.days! : defaults.days,
  };
}
export default function DashboardPage() {
  const { me, can } = useCohortAccess();
  const layout = useWorkspaceView(me, "dashboard", defaults, readLayout);
  const [edit, setEdit] = useState(false);
  const prefs = me?.console;
  const refreshInterval = (prefs?.dashboard_refresh_seconds ?? 30) * 1000;
  const enabled = (key: Section) =>
    key === "overview" ||
    (["review", "totals"].includes(key)
      ? prefs?.show_dashboard_activity !== false
      : prefs?.show_dashboard_chart !== false);
  const overview = useSWR<TenantOverview>("/analytics/", fetcher, {
    refreshInterval,
  });
  const stats = useSWR<Stats>("/stats/", fetcher, { refreshInterval });
  const queue = useSWR<ReviewItem[]>(
    enabled("review") ? "/review-queue/" : null,
    fetcher,
    { refreshInterval },
  );
  const format = useFormatters();
  const data = overview.data;
  if (!data)
    return overview.error ? (
      <ErrorNote error={overview.error} />
    ) : (
      <Loading label="Getting your workspace ready" />
    );
  const graded = data.graded ?? 0;
  const count = queue.data?.length;
  const canGrade = canGradeWork(can);
  const { order, hidden, art, days } = layout.value;
  function update(changes: Partial<typeof defaults>) {
    layout.save({ ...layout.value, ...changes });
  }
  function move(key: Section, direction: number) {
    const next = [...order],
      pos = next.indexOf(key);
    next.splice(pos, 1);
    next.splice(pos + direction, 0, key);
    update({ order: next });
  }
  const visible = order.filter((k) => enabled(k) && !hidden.includes(k));
  const percent = (n: number | null) => (n == null ? "—" : format.percent(n));
  const sections: Record<Section, ReactNode> = {
    overview: (
      <div className="panel summary-strip">
        {[
          [
            "paper",
            "Auto-graded",
            percent(data.automation_rate),
            "/runs",
            "Share graded without an instructor",
          ],
          [
            "target",
            "Mean confidence",
            percent(data.mean_confidence),
            "/evidence",
            "Average confidence across graded runs",
          ],
          [
            "learners",
            "Median score",
            data.median_percentage == null
              ? "—"
              : data.median_percentage.toFixed(1) + "%",
            "/assignments",
            "Middle score across graded submissions",
          ],
          [
            "warning",
            "Escalated",
            percent(data.review_rate),
            "/review",
            "Share of runs held for an instructor",
          ],
        ].map(([icon, label, value, href, hint]) => (
          <Link key={label} href={href} title={hint}>
            <Icon name={icon} size={24} />
            <span>
              <strong>{value}</strong>
              {label}
            </span>
          </Link>
        ))}
      </div>
    ),
    review: (
      <Card
        title={
          <Link className="hover:text-accent" href="/review">
            Awaiting review{" "}
            {count != null && <span className="count">{count}</span>}
          </Link>
        }
        action={
          <Link
            href="/review"
            className="inline-flex min-h-7 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
          >
            View queue
            <Icon name="chevron-right" size={15} className="rtl:rotate-180" />
          </Link>
        }
      >
        {queue.error ? (
          <ErrorNote error={queue.error} />
        ) : !queue.data ? (
          <Loading label="Checking the queue" />
        ) : queue.data.length ? (
          <ul className="divide-y divide-line border-t border-line">
            {queue.data.slice(0, layout.value.count).map((item) => (
              <li key={item.run_id}>
                <Link className="review-line" href={"/runs/" + item.run_id}>
                  <Initials name={item.learner || "Unattributed"} />
                  <span className="min-w-0 flex-1">
                    <strong className="block truncate font-semibold">
                      {item.learner || "Unattributed"}
                    </strong>
                    <span
                      className="block truncate text-xs text-ink-muted"
                      title={item.reasons.join(" · ")}
                    >
                      {item.reasons[0]?.replace(/^held by unknown:\s*/i, "") ||
                        item.rubric ||
                        "Flagged for review"}{" "}
                      · {percent(item.confidence)} confidence
                    </span>
                  </span>
                  <span className="tabular-nums">
                    <b>{+item.points.toFixed(1)}</b> /{" "}
                    {+item.max_points.toFixed(1)}
                  </span>
                  <Icon
                    name="chevron-right"
                    size={15}
                    className="rtl:rotate-180"
                  />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <div className="flex items-center gap-2 py-3 text-sm">
            <Icon name="review" size={18} className="text-ok" />
            <strong>No grades waiting for review</strong>
          </div>
        )}
        {count != null && count < 3 && can("run.read") && (
          <RecentGrading
            refreshInterval={refreshInterval}
            limit={3 - count}
            showNames={can("submission.read")}
          />
        )}
      </Card>
    ),
    scores: (
      <Card
        title="Score distribution"
        subtitle={
          data.mean_percentage == null
            ? "By percentage band"
            : "Average score " + data.mean_percentage.toFixed(1) + "%"
        }
      >
        <div className="pt-5">
          <ChartWithTable
            columns={["Band", "Submissions"]}
            rows={(data.score_histogram ?? []).map((b) => [
              b.label + "%",
              b.count,
            ])}
            caption="Score distribution by ten-point band"
          >
            <Histogram buckets={data.score_histogram ?? []} />
          </ChartWithTable>
        </div>
      </Card>
    ),
    activity: (
      <Activity
        daily={data.daily ?? []}
        days={days}
        change={(days) => update({ days })}
      />
    ),
    totals: (
      <Card title="Workspace totals">
        {stats.error ? (
          <ErrorNote error={stats.error} />
        ) : (
          <div className="grid gap-2 sm:grid-cols-3 xl:grid-cols-5">
            {(
              [
                ["Learners", "learners", stats.data?.learners],
                ["Assignments", "assignments", stats.data?.assignments],
                ["Rubrics", "rubrics", stats.data?.rubrics],
                ["Submissions", "submissions", stats.data?.submissions],
                ["Integrity flags", "integrity", stats.data?.flagged_integrity],
              ] as const
            ).map(([title, slug, value]) => (
              <Link
                href={"/" + slug}
                key={title}
                className="well flex items-center gap-2 p-3 text-[13px] hover:border-accent"
              >
                <Icon name={slug} className="shrink-0 text-accent" />
                {title}
                <b className="ms-auto">{value ?? "—"}</b>
              </Link>
            ))}
          </div>
        )}
      </Card>
    ),
  };
  return (
    <div className="dashboard space-y-4">
      <header className="desk-header">
        <div>
          <h1>Overview</h1>
          <p>
            {graded.toLocaleString()} grade{graded === 1 ? "" : "s"} recorded
            across {(data.runs ?? 0).toLocaleString()} run
            {data.runs === 1 ? "" : "s"}.
          </p>
          <div className="desk-links">
            {canGrade && (
              <Link
                href="/grade"
                className="bg-accent text-white hover:brightness-110"
              >
                <Icon name="plus" size={17} />
                Grade work
              </Link>
            )}
            <Link href="/review" className="desk-secondary">
              <Icon name="review" size={17} />
              Review queue {count != null && <span>{count}</span>}
            </Link>
            {can("rubric.write") && (
              <Link href="/pipelines" className="desk-secondary">
                <Icon name="pipelines" size={17} />
                Build pipeline
              </Link>
            )}
          </div>
        </div>
        {art && (
          <Desk
            canGrade={canGrade}
            stats={stats.error ? undefined : stats.data}
          />
        )}
        <button
          type="button"
          className="customize"
          onClick={() => setEdit(true)}
          disabled={!layout.ready}
          aria-haspopup="dialog"
        >
          <Icon name="sliders" size={16} />
          Customize
        </button>
      </header>
      {overview.error && (
        <div role="alert" className="well p-3 text-sm text-bad">
          Dashboard totals could be out of date.{" "}
          <button
            type="button"
            className="underline"
            onClick={() => void overview.mutate()}
          >
            Refresh totals
          </button>
        </div>
      )}
      <OnboardingChecklist stats={stats.data} />
      <div className="dashboard-sections">
        {visible.map((key, i) => (
          <div
            className={
              ["review", "scores"].includes(key) &&
              [visible[i - 1], visible[i + 1]].some((k) =>
                ["review", "scores"].includes(k),
              )
                ? "paired"
                : "full"
            }
            key={key}
          >
            {sections[key]}
          </div>
        ))}
      </div>
      {!visible.length && (
        <button
          type="button"
          onClick={() => setEdit(true)}
          className="panel w-full p-6 text-accent"
        >
          Choose dashboard sections
        </button>
      )}
      {edit && (
        <Dialog
          open
          onClose={() => setEdit(false)}
          title="Customize dashboard"
          description="This browser saves changes immediately for your account and workspace."
          footer={
            <>
              <Button onClick={() => layout.save(defaults)}>
                Reset layout
              </Button>
              <Button tone="primary" onClick={() => setEdit(false)}>
                Done
              </Button>
            </>
          }
        >
          <div className="space-y-4 text-sm">
            <label className="flex items-center gap-3">
              <input
                type="checkbox"
                checked={art}
                onChange={() => update({ art: !art })}
              />
              Show illustrated shortcuts
            </label>
            <ul className="divide-y divide-line rounded-xl border border-line px-3">
              {order.map((key, i) => (
                <li className="flex items-center py-2" key={key}>
                  <label className="flex min-w-0 flex-1 items-center gap-3">
                    <input
                      type="checkbox"
                      checked={enabled(key) && !hidden.includes(key)}
                      disabled={!enabled(key)}
                      onChange={() =>
                        update({
                          hidden: hidden.includes(key)
                            ? hidden.filter((k) => k !== key)
                            : [...hidden, key],
                        })
                      }
                    />
                    <span>
                      {titles[key]}
                      {!enabled(key) && (
                        <small className="block text-ink-muted">
                          Off in workspace settings
                        </small>
                      )}
                    </span>
                  </label>
                  {[-1, 1].map((step) => (
                    <button
                      type="button"
                      className="tool-icon disabled:opacity-30"
                      key={step}
                      aria-label={
                        "Move " + titles[key] + (step < 0 ? " up" : " down")
                      }
                      onClick={() => move(key, step)}
                      disabled={!order[i + step]}
                    >
                      <Icon name={step < 0 ? "up" : "down"} />
                    </button>
                  ))}
                </li>
              ))}
            </ul>
            <label className="flex items-center justify-between gap-2">
              Review rows
              <select
                value={layout.value.count}
                onChange={(e) => update({ count: Number(e.target.value) })}
                className="well px-3 py-1.5"
              >
                {[3, 4, 6, 10].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            {layout.temporary && (
              <p role="status" className="text-warn">
                Browser storage is blocked. Reloading will reset these changes.
              </p>
            )}
          </div>
        </Dialog>
      )}
    </div>
  );
}

function RecentGrading({
  refreshInterval,
  limit,
  showNames,
}: {
  refreshInterval: number;
  limit: number;
  showNames: boolean;
}) {
  const { data, error } = useSWR<Paginated<LabeledRun>>(
    "/runs/?status=completed&ordering=-created_at,-id&page_size=3",
    fetcher,
    { refreshInterval },
  );
  if (error) return <ErrorNote error={error} />;
  if (!data?.results.length) return null;
  return (
    <section className="mt-2 border-t border-line pt-3">
      <div className="flex items-center justify-between">
        <h3 className="text-[13px] font-semibold">Recently graded</h3>
        <Link
          href="/runs?status=completed"
          className="inline-flex min-h-7 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
        >
          All completed runs{" "}
          <Icon name="chevron-right" size={15} className="rtl:rotate-180" />
        </Link>
      </div>
      <ul>
        {data.results.slice(0, limit).map((run) => {
          const when = new Date(run.finished_at || run.created_at);
          return (
            <li key={run.id}>
              <Link className="review-line" href={"/runs/" + run.id}>
                <Icon name="paper" className="shrink-0 text-ink-faint" />
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium">
                    {(showNames && run.learner_name) ||
                      run.assignment_title ||
                      "Run " + run.id.slice(0, 8)}
                  </div>
                  <div className="truncate text-xs text-ink-muted">
                    {showNames &&
                      run.learner_name &&
                      run.assignment_title &&
                      run.assignment_title + " · "}
                    <time dateTime={when.toISOString()}>
                      {when.toLocaleString(undefined, {
                        day: "numeric",
                        month: "short",
                        hour: "numeric",
                        minute: "2-digit",
                      })}
                    </time>
                  </div>
                </div>
                {run.grade && (
                  <span className="font-semibold tabular-nums">
                    {+run.grade.percentage.toFixed(1)}%
                  </span>
                )}
                <Icon
                  name="chevron-right"
                  size={15}
                  className="rtl:rotate-180"
                />
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
