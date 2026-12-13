"use client";

import { SceneHeader } from "@/components/extension-header";
import { use } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ListChecks, Paperclip } from "lucide-react";
import { canGradeCollected } from "../../grade/collected";

import { actionLink, useCohortAccess } from "@/components/cohort-controls";
import { ChartWithTable, Histogram, useFormatters } from "@/components/charts";
import { Card, ErrorNote, Loading, Stat } from "@/components/primitives";
import { fetcher } from "@/lib/api";
import type { AssignmentRow, CohortAnalytics } from "@/lib/panels";

export default function AssignmentPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const { can } = useCohortAccess();
  const assignment = useSWR<AssignmentRow>(`/assignments/${id}/`, fetcher);
  const stats = useSWR<CohortAnalytics>(
    can("analytics.read") ? `/analytics/?assignment=${id}` : null,
    fetcher,
  );

  if (assignment.error) return <ErrorNote error={assignment.error} />;
  if (!assignment.data) return <Loading />;
  const row = assignment.data;

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <Link href="/assignments" className="text-sm text-accent hover:underline">
        Back to all assignments
      </Link>
      <SceneHeader scene="metrics">
        <h1 className="text-2xl font-semibold tracking-tight">{row.title}</h1>
        <p className="mt-1 text-sm text-ink-muted">
          {row.slug} ·{" "}
          {row.due_at
            ? `Due ${new Date(row.due_at).toLocaleString()}`
            : "No deadline"}
          {row.late_penalty_per_day > 0 &&
            ` · ${Number((row.late_penalty_per_day * 100).toFixed(2))}% penalty per day late`}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          {canGradeCollected(can) && (
            <Link
              href={`/grade?assignment=${id}&from=submissions`}
              className={actionLink}
            >
              <ListChecks size={16} aria-hidden /> Grade existing work
            </Link>
          )}
          {canGradeCollected(can) && can("submission.write") && (
            <Link href={`/grade?assignment=${id}`} className={actionLink}>
              <Paperclip size={16} aria-hidden /> Grade a new solution
            </Link>
          )}
          {can("submission.read") && (
            <Link href={`/submissions?assignment=${id}`} className={actionLink}>
              {stats.data
                ? `Submissions (${stats.data.submissions})`
                : "View submissions"}
            </Link>
          )}
          {can("submission.read") && can("run.read") && (
            <Link
              href={`/submissions?assignment=${id}&status=ungraded`}
              className={actionLink}
            >
              Find ungraded work
            </Link>
          )}
          {can("rubric.write") && (
            <Link href="/settings/assignments" className={actionLink}>
              Manage assignments
            </Link>
          )}
        </div>
      </SceneHeader>

      {(row.description || row.instructions) && (
        <details className="panel p-4" open={!can("analytics.read")}>
          <summary className="cursor-pointer text-sm font-medium">
            Assignment brief
          </summary>
          {row.description && (
            <p className="mt-3 text-sm text-ink-muted">{row.description}</p>
          )}
          {row.instructions && (
            <p className="mt-3 whitespace-pre-wrap text-sm leading-6">
              {row.instructions}
            </p>
          )}
        </details>
      )}
      {stats.error ? (
        <ErrorNote error={stats.error} />
      ) : stats.isLoading ? (
        <Loading label="Loading cohort results" />
      ) : (
        stats.data && <Results data={stats.data} />
      )}
    </div>
  );
}

function Results({ data }: { data: CohortAnalytics }) {
  const format = useFormatters();
  return (
    <>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Graded runs"
          value={data.graded}
          hint="Includes repeated runs on the same submission"
        />
        <Stat
          label="Median"
          value={
            data.median_percentage === null
              ? "—"
              : `${data.median_percentage.toFixed(1)}%`
          }
        />
        <Stat
          label="Mean"
          value={
            data.mean_percentage === null
              ? "—"
              : `${data.mean_percentage.toFixed(1)}%`
          }
        />
        <Stat
          label="Pass rate"
          value={data.pass_rate == null ? "—" : format.percent(data.pass_rate)}
        />
      </div>

      {data.graded > 0 && data.score_histogram?.length > 0 && (
        <Card title="Distribution">
          <ChartWithTable
            columns={["Band", "Graded runs"]}
            rows={data.score_histogram.map((b) => [`${b.label}%`, b.count])}
            caption="Score distribution for this assignment"
          >
            <Histogram buckets={data.score_histogram} />
          </ChartWithTable>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card
          title="Hardest criteria"
          subtitle="Average percentage of points earned for each criterion"
        >
          {data.hardest_criteria?.length ? (
            <ul className="space-y-3">
              {data.hardest_criteria.map((criterion) => (
                <li key={criterion.criterion}>
                  <div className="flex items-baseline justify-between gap-3 text-sm">
                    <span>{criterion.title ?? criterion.criterion}</span>
                    <span className="tabular-nums text-ink-muted">
                      {format.percent(criterion.mean_ratio)}
                    </span>
                  </div>
                  <div
                    className="mt-1 h-1.5 overflow-hidden bg-surface-sunken"
                    role="img"
                    aria-label={`${format.percent(criterion.mean_ratio)} cohort mean`}
                  >
                    <div
                      className="h-full rounded-md"
                      style={{
                        width: `${criterion.mean_ratio * 100}%`,
                        background:
                          criterion.mean_ratio < 0.5
                            ? "rgb(var(--bad))"
                            : criterion.mean_ratio < 0.75
                              ? "rgb(var(--warn))"
                              : "rgb(var(--ok))",
                      }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-6 text-center text-sm text-ink-faint">
              Scores will appear here once a run grades individual criteria.
            </p>
          )}
        </Card>

        <Card
          title="Common mistakes"
          subtitle="Number of times each issue appeared across grading runs"
        >
          {data.common_mistakes?.length ? (
            <ul className="divide-y divide-line">
              {data.common_mistakes.map((mistake) => (
                <li key={mistake.key} className="flex items-start gap-3 py-2">
                  <span className="mt-0.5 shrink-0 rounded-md bg-surface-sunken px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                    {mistake.count}×
                  </span>
                  <span className="text-sm text-ink-muted">
                    {mistake.example || mistake.key}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="py-6 text-center text-sm text-ink-faint">
              No common mistakes to show yet.
            </p>
          )}
        </Card>
      </div>
    </>
  );
}
