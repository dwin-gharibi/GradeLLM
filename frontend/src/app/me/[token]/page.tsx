"use client";

import { SceneHeader } from "@/components/extension-header";
import { use, useState } from "react";
import useSWR from "swr";
import clsx from "clsx";
import { Loading } from "@/components/primitives";
import { Button, SelectInput } from "@/components/panels/form";
import { Icon } from "@/components/icon";

import { BoardMeta, StandingsTable } from "@/components/panels/standings";
import { RegradeRequestForm } from "@/components/regrade-request-form";
import {
  ApiError,
  shared,
  type ParticipantDashboard,
  type Standings,
} from "@/lib/api";

function Trend({ value }: { value: number }) {
  if (Math.abs(value) < 0.02)
    return <span className="text-ink-faint">flat</span>;
  return (
    <span className={value > 0 ? "text-ok" : "text-bad"}>
      {value > 0 ? "improving" : "slipping"}
    </span>
  );
}

export default function ParticipantPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = use(params);
  const [openRun, setOpenRun] = useState<string | null>(null);
  const [sort, setSort] = useState("recent");

  const me = useSWR<ParticipantDashboard>(
    `me:${token}`,
    () => shared.dashboard(token),
    { refreshInterval: 30_000 },
  );
  const table = useSWR<Standings>(
    me.data?.standing ? `me-standings:${token}` : null,
    () => shared.myStandings(token),
    {
      refreshInterval: (latest) =>
        latest ? Math.max(5, latest.board.refresh_seconds) * 1000 : 20_000,
    },
  );

  if (me.error) {
    const expired = me.error instanceof ApiError && me.error.status === 404;
    return (
      <main className="mx-auto max-w-2xl px-4 py-10">
        <SceneHeader scene="access">
          <h1 className="text-lg font-semibold">
            {expired
              ? "This link no longer works"
              : "Your results could not be loaded"}
          </h1>
          <p className="mt-2 text-sm text-ink-muted">
            {expired
              ? "It may have expired or been withdrawn. Ask whoever ran the contest for a new one."
              : "Please try again in a moment."}
          </p>
          {!expired && (
            <button
              type="button"
              className="mt-3 underline"
              onClick={() => void me.mutate()}
            >
              Try again
            </button>
          )}
        </SceneHeader>
      </main>
    );
  }

  const data = me.data;
  const attempts = [...(data?.attempts ?? [])].sort((a, b) =>
    sort === "recent"
      ? Date.parse(b.at) - Date.parse(a.at)
      : sort === "best"
        ? b.percentage - a.percentage
        : a.percentage - b.percentage,
  );

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-4 py-10 [overflow-wrap:anywhere]">
      {me.isLoading && <Loading label="Reading your results" />}

      {data && (
        <>
          <SceneHeader scene="results" className="space-y-1">
            <h1 className="text-2xl font-semibold">{data.you.name}</h1>
            <p className="text-sm text-ink-muted">
              {data.attempts.length} released result
              {data.attempts.length === 1 ? "" : "s"}
              {data.pending > 0 && (
                <>
                  {" · "}
                  <span className="text-warn">
                    {data.pending} still being marked
                  </span>
                </>
              )}
            </p>
            <nav className="flex flex-wrap gap-x-4 gap-y-2 pt-3 text-sm font-medium text-accent">
              <a className="hover:underline" href="#attempts">
                Results
              </a>
              {!!data.skills.length && (
                <a className="hover:underline" href="#skills">
                  Skills
                </a>
              )}
              {data.standing && (
                <a className="hover:underline" href="#standings">
                  Standings
                </a>
              )}
            </nav>
          </SceneHeader>

          {data.standing && (
            <section id="standings" className="scroll-mt-5 space-y-3">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="font-medium">{data.standing.board.title}</h2>
                <p className="rounded-lg bg-accent-soft px-3 py-1.5 text-sm font-medium tabular-nums text-accent">
                  {data.standing.position
                    ? `#${data.standing.position} of ${data.standing.entrants}`
                    : "not placed yet"}
                </p>
              </div>
              {table.error ? (
                <Button onClick={() => void table.mutate()}>
                  Retry standings
                </Button>
              ) : table.data ? (
                <>
                  <StandingsTable data={table.data} dense />
                  <BoardMeta data={table.data} />
                </>
              ) : (
                <p className="text-xs text-ink-faint">Reading the board…</p>
              )}
            </section>
          )}

          <section id="attempts" className="scroll-mt-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold tracking-tight">
                Your results
              </h2>
              {attempts.length > 1 && (
                <div>
                  <SelectInput
                    aria-label="Sort your results"
                    value={sort}
                    onChange={(e) => setSort(e.target.value)}
                  >
                    <option value="recent">Most recent</option>
                    <option value="best">Highest score</option>
                    <option value="lowest">Lowest score</option>
                  </SelectInput>
                </div>
              )}
            </div>
            {!data.attempts.length && (
              <p className="rounded border border-line-strong p-6 text-center text-sm text-ink-muted">
                {data.pending > 0
                  ? "Your work has been received and is being marked."
                  : "Nothing has been released to you yet."}
              </p>
            )}
            {attempts.map((attempt) => (
              <article key={attempt.run_id} className="panel p-5">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div>
                    <h3 className="font-medium">{attempt.assignment}</h3>
                    <p className="mt-1 text-xs text-ink-muted">
                      {new Date(attempt.at).toLocaleString()}
                    </p>
                  </div>
                  <p className="font-mono text-sm">
                    {attempt.points.toFixed(1)}
                    <span className="text-ink-faint">
                      /{attempt.max_points.toFixed(0)}
                    </span>
                    <span
                      className={clsx(
                        "ml-2",
                        attempt.passed ? "text-ok" : "text-bad",
                      )}
                    >
                      {attempt.letter}
                    </span>
                  </p>
                </div>
                <div
                  aria-hidden
                  className="my-3 h-1.5 rounded-full bg-surface-sunken"
                >
                  <div
                    className={clsx(
                      "h-full rounded-full",
                      attempt.passed ? "bg-accent" : "bg-warn",
                    )}
                    style={{
                      width:
                        Math.max(0, Math.min(100, attempt.percentage)) + "%",
                    }}
                  />
                </div>
                {attempt.summary && (
                  <p className="mt-2 text-sm text-ink">{attempt.summary}</p>
                )}
                {attempt.feedback.length > 0 && (
                  <>
                    <button
                      type="button"
                      onClick={() =>
                        setOpenRun(
                          openRun === attempt.run_id ? null : attempt.run_id,
                        )
                      }
                      aria-expanded={openRun === attempt.run_id}
                      className="mt-3 inline-flex items-center gap-1 text-[13px] font-medium text-accent hover:underline"
                    >
                      <Icon
                        name={
                          openRun === attempt.run_id
                            ? "chevron-down"
                            : "chevron-right"
                        }
                        size={14}
                      />
                      {openRun === attempt.run_id ? "Hide" : "Show"} feedback (
                      {attempt.feedback.length})
                    </button>
                    {openRun === attempt.run_id && (
                      <ul className="mt-3 space-y-3 border-t border-line-strong pt-3">
                        {attempt.feedback.map((line, index) => (
                          <li key={index}>
                            <p className="text-sm font-medium">{line.title}</p>
                            <p className="text-sm text-ink-muted">
                              {line.body}
                            </p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
                <RegradeRequestForm
                  participantToken={token}
                  submissionId={attempt.run_id}
                />
              </article>
            ))}
          </section>

          {data.skills.length > 0 && (
            <section id="skills" className="panel scroll-mt-5 space-y-3 p-5">
              <h2 className="text-lg font-semibold tracking-tight">
                Skill progress
              </h2>
              {!!data.improving.length && (
                <p className="text-sm text-ok">
                  Improving in {data.improving.join(", ")}
                </p>
              )}
              {!!data.weakest.length && (
                <p className="text-sm text-ink-muted">
                  Practice next · {data.weakest.join(", ")}
                </p>
              )}
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-line-strong text-left text-xs uppercase tracking-wide text-ink-faint">
                      <th className="py-2 pr-3 font-medium">Criterion</th>
                      <th className="py-2 pr-3 text-right font-medium">Best</th>
                      <th className="py-2 pr-3 text-right font-medium">
                        Average
                      </th>
                      <th className="py-2 pr-3 text-right font-medium">
                        Trend
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.skills.map((skill) => (
                      <tr
                        key={skill.criterion}
                        className="border-b border-line"
                      >
                        <td className="py-2 pr-3">{skill.criterion}</td>
                        <td className="py-2 pr-3 text-right font-mono tabular-nums">
                          {Math.round(skill.best * 100)}%
                        </td>
                        <td className="py-2 pr-3 text-right font-mono tabular-nums">
                          {Math.round(skill.mean * 100)}%
                        </td>
                        <td className="py-2 pr-3 text-right text-xs">
                          <Trend value={skill.trend} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </main>
  );
}
