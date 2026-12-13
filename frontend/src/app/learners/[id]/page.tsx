"use client";

import { SceneHeader } from "@/components/extension-header";
import { use, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { useRouter } from "next/navigation";
import clsx from "clsx";

import { ChartWithTable, TimeSeries, seriesColor } from "@/components/charts";
import {
  actionLink,
  filterStyle,
  Initials,
  useCohortAccess,
} from "@/components/cohort-controls";
import { LearnerEditor } from "@/components/panels/learner-editor";
import { Card, Empty, ErrorNote, Loading, Stat } from "@/components/primitives";
import { fetcher } from "@/lib/api";
import { signed, type LearnerRow, type Portfolio } from "@/lib/panels";

export default function LearnerPortfolioPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const router = useRouter();
  const { can } = useCohortAccess();
  const canEdit = can("submission.read") && can("submission.write");
  const [editing, setEditing] = useState(false);
  const [order, setOrder] = useState("mean");
  const portfolio = useSWR<Portfolio>(`/learners/${id}/portfolio/`, fetcher);
  const learner = useSWR<LearnerRow>(`/learners/${id}/`, fetcher);

  if (portfolio.error) return <ErrorNote error={portfolio.error} />;
  if (portfolio.isLoading || !portfolio.data) return <Loading />;

  const data = portfolio.data;
  const marks = data.timeline.map((entry) => entry.percentage);
  const mean =
    marks.length > 0 ? marks.reduce((a, b) => a + b, 0) / marks.length : null;
  const movement = marks.length > 1 ? marks[marks.length - 1] - marks[0] : null;
  const best = marks.length > 0 ? Math.max(...marks) : null;
  const skills = [...data.skills].sort((a, b) => {
    if (order === "latest") return a.latest - b.latest;
    if (order === "change") return a.latest - a.first - (b.latest - b.first);
    if (order === "strength") return b.mean - a.mean;
    return a.mean - b.mean;
  });

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <Link href="/learners" className="text-sm text-accent hover:underline">
        Back to all learners
      </Link>
      <SceneHeader
        scene="people"
        className="flex flex-wrap items-center justify-between gap-3"
      >
        <div className="flex min-w-0 items-center gap-3">
          <Initials name={data.learner.name} />
          <div>
            <h1 className="text-2xl font-semibold tracking-tight">
              {data.learner.name}
            </h1>
            <p className="mt-1 text-sm text-ink-muted">
              {marks.length} graded run{marks.length === 1 ? "" : "s"}
              {learner.data?.email && ` · ${learner.data.email}`}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href={`/submissions?learner=${id}`} className={actionLink}>
            View submissions
          </Link>
          {canEdit && learner.data && (
            <button
              type="button"
              className={actionLink}
              onClick={() => setEditing(!editing)}
            >
              {editing ? "Cancel" : "Edit learner"}
            </button>
          )}
        </div>
      </SceneHeader>

      {canEdit && editing && learner.data && (
        <LearnerEditor
          learner={learner.data}
          onCancel={() => setEditing(false)}
          onChanged={(updated) => {
            setEditing(false);
            if (!updated) return router.replace("/learners");
            learner.mutate(updated);
            portfolio.mutate();
          }}
        />
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat
          label="Mean"
          value={mean === null ? "—" : `${mean.toFixed(1)}%`}
          hint={`across ${marks.length} graded run${marks.length === 1 ? "" : "s"}`}
        />
        <Stat
          label="Best"
          value={best === null ? "—" : `${best.toFixed(1)}%`}
        />
        <Stat
          label="Movement"
          value={movement === null ? "—" : `${signed(movement)}`}
          hint="change from first to latest score"
          tone={
            movement === null
              ? "neutral"
              : movement > 0.5
                ? "ok"
                : movement < -0.5
                  ? "bad"
                  : "neutral"
          }
        />
        <Stat
          label="Practice next"
          value={data.weakest[0] ?? "—"}
          hint={
            data.weakest.length > 1
              ? `then ${data.weakest.slice(1).join(", ")}`
              : "criterion with the lowest average score"
          }
        />
      </div>

      <Card
        title="Score history"
        subtitle="Graded runs, including repeat evaluations"
      >
        {data.timeline.length === 0 ? (
          <Empty>No graded work yet.</Empty>
        ) : (
          <ChartWithTable
            columns={["When", "Assignment", "Score", "Grade", "Confidence"]}
            caption={`${data.learner.name}: score on each graded run`}
            rows={data.timeline.map((entry) => [
              new Date(entry.at).toLocaleDateString(),
              entry.assignment,
              `${entry.percentage.toFixed(1)}%`,
              entry.letter,
              `${Math.round(entry.confidence * 100)}%`,
            ])}
          >
            <TimeSeries
              points={data.timeline.map((entry) => ({
                label: new Date(entry.at).toLocaleDateString(),
                value: entry.percentage,
              }))}
              format={(value) => `${value.toFixed(1)}%`}
              color={seriesColor(0)}
            />
          </ChartWithTable>
        )}
      </Card>

      <Card
        title="Skills"
        subtitle="Movement shows the change from the first score to the latest, in percentage points."
        action={
          <select
            aria-label="Sort skills"
            className={filterStyle}
            value={order}
            onChange={(event) => setOrder(event.target.value)}
          >
            <option value="mean">Lowest average</option>
            <option value="strength">Highest average</option>
            <option value="latest">Lowest recent score</option>
            <option value="change">Largest decline</option>
          </select>
        }
      >
        {data.skills.length === 0 ? (
          <Empty>No criterion has been scored for this learner yet.</Empty>
        ) : (
          <div className="max-w-full overflow-x-auto">
            <table className="w-full min-w-[42rem] text-sm [&_td]:px-2 [&_th]:px-2">
              <caption className="sr-only">
                Per-criterion performance and movement
              </caption>
              <thead>
                <tr className="border-b border-line text-xs uppercase tracking-wide text-ink-faint">
                  <th scope="col" className="pb-2 text-start font-medium">
                    Criterion
                  </th>
                  <th scope="col" className="pb-2 font-medium">
                    Mean
                  </th>
                  <th scope="col" className="pb-2 text-end font-medium">
                    First
                  </th>
                  <th scope="col" className="pb-2 text-end font-medium">
                    Latest
                  </th>
                  <th scope="col" className="pb-2 text-end font-medium">
                    Best
                  </th>
                  <th scope="col" className="pb-2 text-end font-medium">
                    Movement
                  </th>
                  <th scope="col" className="pb-2 text-end font-medium">
                    Samples
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {skills.map((skill) => {
                  const move = skill.latest - skill.first;
                  return (
                    <tr key={skill.criterion}>
                      <td className="py-2">
                        {skill.criterion}
                        {data.improving.includes(skill.criterion) && (
                          <span className="ms-2 rounded-md bg-ok-soft px-1.5 py-0.5 text-[10px] uppercase text-ok">
                            improving
                          </span>
                        )}
                        {data.declining.includes(skill.criterion) && (
                          <span className="ms-2 rounded-md bg-bad-soft px-1.5 py-0.5 text-[10px] uppercase text-bad">
                            declining
                          </span>
                        )}
                      </td>
                      <td className="w-40 py-2">
                        <div className="flex items-center gap-2 tabular-nums">
                          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                            <div
                              className="h-full rounded-full bg-accent"
                              style={{ width: `${skill.mean * 100}%` }}
                            />
                          </div>
                          {(skill.mean * 100).toFixed(0)}%
                        </div>
                      </td>
                      <td className="py-2 text-end tabular-nums text-ink-muted">
                        {(skill.first * 100).toFixed(0)}%
                      </td>
                      <td className="py-2 text-end tabular-nums text-ink-muted">
                        {(skill.latest * 100).toFixed(0)}%
                      </td>
                      <td className="py-2 text-end tabular-nums text-ink-muted">
                        {(skill.best * 100).toFixed(0)}%
                      </td>
                      <td
                        className={clsx(
                          "py-2 text-end tabular-nums",
                          Math.abs(move) < 0.005
                            ? "text-ink-faint"
                            : move > 0
                              ? "text-ok"
                              : "text-bad",
                        )}
                      >
                        {signed(move * 100, 0)}
                      </td>
                      <td className="py-2 text-end tabular-nums text-ink-faint">
                        {skill.samples}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card title="Runs" subtitle="Grading history for this learner">
        {data.timeline.length === 0 ? (
          <Empty>No grading runs for this learner yet.</Empty>
        ) : (
          <ul className="divide-y divide-line">
            {[...data.timeline]
              .sort(
                (a, b) => new Date(b.at).getTime() - new Date(a.at).getTime(),
              )
              .map((entry) => (
                <li
                  key={entry.run_id}
                  className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2"
                >
                  <Link
                    href={`/runs/${entry.run_id}`}
                    className="font-mono text-xs text-accent hover:underline"
                  >
                    {entry.run_id.slice(0, 8)}
                  </Link>
                  <span className="text-sm">{entry.assignment}</span>
                  <span className="tabular-nums text-sm">
                    {entry.percentage.toFixed(1)}%
                  </span>
                  <span
                    className={clsx(
                      "text-sm font-medium",
                      entry.passed ? "text-ok" : "text-bad",
                    )}
                  >
                    {entry.letter}
                  </span>
                  <span className="ms-auto text-xs text-ink-faint">
                    {new Date(entry.at).toLocaleString()}
                  </span>
                </li>
              ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
