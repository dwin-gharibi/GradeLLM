"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import useSWR from "swr";
import {
  ArrowUpRight,
  Files,
  FileSearch,
  Flag,
  GitCompareArrows,
  Info,
  ListChecks,
  UsersRound,
} from "lucide-react";

import { SceneHeader } from "@/components/extension-header";
import {
  actionLink,
  filterStyle,
  SearchBox,
  useCohortAccess,
} from "@/components/cohort-controls";
import {
  Empty,
  ErrorNote,
  Loading,
  SeverityBadge,
} from "@/components/primitives";
import { fetcher, type Paginated } from "@/lib/api";
import {
  clusterIntegrity,
  type CohortAnalytics,
  type IntegrityFinding,
  type IntegrityMatch,
} from "@/lib/panels";
import styles from "../compare/review.module.css";

const WINDOWS = [20, 50, 100];
const textLink =
  "inline-flex min-w-0 items-center gap-1 font-medium text-accent hover:underline";
const heading =
  "flex items-center gap-2 text-base font-semibold tracking-tight";

function learner(name: string | undefined, id: string) {
  return name && name !== "unknown" ? name : "Submission " + id.slice(0, 8);
}

function similarity(finding: IntegrityFinding, match: IntegrityMatch) {
  if (finding.key === "integrity.exact_duplicate") return "Identical";
  if (match.similarity == null) return "Similar";
  return Number((match.similarity * 100).toFixed(1)) + "% similar";
}

type MatchRow = { finding: IntegrityFinding; match: IntegrityMatch | null };

function MatchGroup({
  rank,
  submissions,
  rows,
  runBySubmission,
}: {
  rank: number;
  submissions: number;
  rows: MatchRow[];
  runBySubmission: Map<string, string>;
}) {
  const [limit, setLimit] = useState(4);
  return (
    <section className="min-w-0 border-t border-line">
      <div className="flex flex-wrap items-center justify-between gap-2 bg-surface-muted/50 px-3 py-2">
        <h3 className="text-sm font-semibold">
          Group {rank} · {submissions}{" "}
          {submissions === 1 ? "submission" : "submissions"}
        </h3>
        <span className="text-xs tabular-nums text-ink-muted">
          {rows.length} {rows.length === 1 ? "record" : "records"}
        </span>
      </div>
      <ul className="divide-y divide-line">
        {rows.slice(0, limit).map(({ finding, match }, index) => {
          const source = learner(finding.learner, finding.submissionId);
          const target =
            match && learner(match.matched_learner, match.matched_submission);
          const peerRun =
            match && runBySubmission.get(match.matched_submission);
          return (
            <li
              key={finding.runId + "-" + index}
              className="space-y-2.5 px-3 py-3"
            >
              <div className="grid min-w-0 gap-3 text-sm sm:grid-cols-2">
                <div className="min-w-0 space-y-1">
                  <Link
                    href={
                      "/submissions?id=" +
                      encodeURIComponent(finding.submissionId)
                    }
                    className="font-medium hover:text-accent hover:underline"
                    title={"Open submission " + finding.submissionId}
                  >
                    {source}
                  </Link>
                  {match && (
                    <bdi
                      dir="ltr"
                      className="block font-mono text-xs text-ink-muted"
                    >
                      {match.path}
                    </bdi>
                  )}
                </div>
                {match ? (
                  <div className="min-w-0 space-y-1">
                    <span className="text-xs text-ink-muted">
                      Matched with{" "}
                    </span>
                    <Link
                      href={
                        "/submissions?id=" +
                        encodeURIComponent(match.matched_submission)
                      }
                      className="font-medium hover:text-accent hover:underline"
                      title={"Open submission " + match.matched_submission}
                    >
                      {target}
                    </Link>
                    <bdi
                      dir="ltr"
                      className="block font-mono text-xs text-ink-muted"
                    >
                      {match.matched_path || match.path}
                    </bdi>
                  </div>
                ) : (
                  <p className="text-[13px] text-ink-muted">
                    {finding.summary}
                  </p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
                {match && (
                  <span className="inline-flex items-center gap-1.5 font-medium tabular-nums">
                    <Files size={14} aria-hidden className="text-ink-muted" />
                    {similarity(finding, match)}
                  </span>
                )}
                <Link
                  className={textLink + " min-h-7"}
                  href={"/runs/" + encodeURIComponent(finding.runId)}
                  aria-label={
                    "Open run #" + finding.runId.slice(-6) + " for " + source
                  }
                >
                  Run #{finding.runId.slice(-6)}{" "}
                  <ArrowUpRight size={14} aria-hidden />
                </Link>
                {peerRun && peerRun !== finding.runId && (
                  <Link
                    className={textLink + " min-h-7"}
                    href={
                      "/compare?left=" +
                      encodeURIComponent(finding.runId) +
                      "&right=" +
                      encodeURIComponent(peerRun)
                    }
                    aria-label={"Compare runs for " + source + " and " + target}
                  >
                    <GitCompareArrows size={14} aria-hidden /> Compare runs
                  </Link>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {rows.length > limit && (
        <button
          type="button"
          className={textLink + " px-3 py-2 text-[13px]"}
          onClick={() => setLimit(limit + 10)}
        >
          Show more records ({rows.length - limit} remaining)
        </button>
      )}
    </section>
  );
}

export default function IntegrityPage() {
  const { can } = useCohortAccess();
  const [shown, setShown] = useState(12);
  const [query, setQuery] = useState("");
  function filter(value: string) {
    setQuery(value);
    setShown(12);
  }
  const [window_, setWindow] = useState(50);
  const assignments = useSWR<Paginated<{ id: string; title: string }>>(
    "/assignments/?page_size=200",
    fetcher,
  );
  const [assignment, setAssignment] = useState<string | null>(null);
  const activeAssignment =
    assignment ?? assignments.data?.results?.[0]?.id ?? null;

  const cohort = useSWR<CohortAnalytics>(
    activeAssignment && can("analytics.read")
      ? `/analytics/?assignment=${activeAssignment}`
      : null,
    fetcher,
  );

  const evidence = useSWR<{ findings: IntegrityFinding[]; read: number }>(
    activeAssignment
      ? `/runs/integrity-findings/?assignment=${activeAssignment}&limit=${window_}`
      : null,
    fetcher,
    { revalidateOnFocus: false },
  );
  const clusters = useMemo(
    () => clusterIntegrity(evidence.data?.findings ?? []),
    [evidence.data],
  );

  const cohortIntegrity = (cohort.data?.common_mistakes ?? []).filter((row) =>
    row.key.startsWith("integrity."),
  );

  const { groups, runBySubmission, frequent } = useMemo(() => {
    const runBySubmission = new Map<string, string>();
    const rows = new Map<string, MatchRow[]>();
    const files = new Map<string, number>();
    for (const finding of evidence.data?.findings ?? []) {
      runBySubmission.set(finding.submissionId, finding.runId);
      const records = rows.get(finding.submissionId) ?? [];
      if (!finding.matches.length) records.push({ finding, match: null });
      for (const match of finding.matches) {
        records.push({ finding, match });
        files.set(match.path, (files.get(match.path) ?? 0) + 1);
      }
      rows.set(finding.submissionId, records);
    }
    const groups = clusters.map((cluster, index) => ({
      cluster,
      rank: index + 1,
      records: cluster.members.flatMap(
        (member) => rows.get(member.submissionId) ?? [],
      ),
    }));
    const frequent = [...files.entries()]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 10);
    return { groups, runBySubmission, frequent };
  }, [clusters, evidence.data]);
  const term = query.trim().toLowerCase();
  const visible = groups
    .map((group) => ({
      ...group,
      records: term
        ? group.records.filter(({ finding, match }) =>
            [
              finding.learner,
              finding.submissionId,
              finding.runId,
              match?.path,
              match?.matched_path,
              match?.matched_learner,
              match?.matched_submission,
            ].some((text) => text?.toLowerCase().includes(term)),
          )
        : group.records,
    }))
    .filter((group) => group.records.length);
  const involved = clusters.reduce(
    (sum, cluster) => sum + cluster.members.length,
    0,
  );

  return (
    <div className={styles.workspace}>
      <SceneHeader scene="integrity">
        <h1 className="text-2xl font-semibold tracking-tight">
          Academic integrity
        </h1>
        <p className="mt-1.5 max-w-xl text-sm text-ink-muted">
          Check matching files against the starter project and permitted
          collaboration before raising a concern.
        </p>
      </SceneHeader>
      <div className="flex flex-wrap items-end gap-3 border-y border-line py-3">
        <label className="grid min-w-0 flex-[2_1_16rem] gap-1.5 text-xs font-medium text-ink-muted">
          Assignment
          <select
            aria-label="Assignment"
            value={activeAssignment ?? ""}
            onChange={(event) => {
              setAssignment(event.target.value);
              filter("");
            }}
            className={filterStyle + " w-full"}
            disabled={!assignments.data?.results.length}
          >
            {!assignments.data?.results.length && (
              <option value="">
                {assignments.isLoading ? "Loading…" : "No assignments"}
              </option>
            )}
            {assignments.data?.results.map((option) => (
              <option key={option.id} value={option.id}>
                {option.title}
              </option>
            ))}
          </select>
        </label>
        <label className="grid min-w-0 flex-[1_1_9rem] gap-1.5 text-xs font-medium text-ink-muted">
          Recent runs
          <select
            aria-label="How many recent runs to read"
            value={window_}
            onChange={(event) => {
              setWindow(Number(event.target.value));
              setShown(12);
            }}
            className={filterStyle}
          >
            {WINDOWS.map((value) => (
              <option key={value} value={value}>
                Latest {value} runs
              </option>
            ))}
          </select>
        </label>
        <Link href="/flags" className={actionLink + " min-h-10"}>
          <Flag size={15} aria-hidden /> Review flags
        </Link>
      </div>

      {assignments.error ? (
        <ErrorNote
          error={assignments.error}
          onRetry={() => void assignments.mutate()}
        />
      ) : assignments.isLoading ? (
        <Loading />
      ) : !activeAssignment ? (
        <Empty>
          Choose an assignment with graded work to compare submissions.
        </Empty>
      ) : evidence.error ? (
        <ErrorNote
          error={evidence.error}
          onRetry={() => void evidence.mutate()}
        />
      ) : !evidence.data ? (
        <Loading
          label={"Reading integrity evidence from " + window_ + " runs"}
        />
      ) : (
        <>
          <div
            role="status"
            className="flex flex-wrap gap-x-6 gap-y-2 py-4 text-[13px] text-ink-muted"
          >
            {(
              [
                [ListChecks, evidence.data.read, "Runs checked"],
                [UsersRound, groups.length, "Groups found"],
                [Files, involved, "Submissions involved"],
              ] as const
            ).map(([Icon, value, label]) => (
              <span key={label} className="inline-flex items-center gap-1.5">
                <Icon size={16} aria-hidden /> {label}
                <strong className="text-sm font-semibold tabular-nums text-ink">
                  {value}
                </strong>
              </span>
            ))}
          </div>
          <div className={styles.evidence}>
            <div className="min-w-0">
              {!groups.length ? (
                <Empty>
                  No matching files were reported in the {evidence.data.read}{" "}
                  recent runs checked.
                </Empty>
              ) : (
                <>
                  <div className="mb-3 flex flex-wrap items-center gap-3">
                    <h2 className={heading}>
                      <FileSearch
                        size={17}
                        aria-hidden
                        className="text-ink-muted"
                      />{" "}
                      Matching files
                    </h2>
                    <SearchBox
                      label="Search file matches"
                      hint="Find a learner, file or run"
                      value={query}
                      onChange={filter}
                    />
                  </div>
                  {term && (
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                      <span role="status">
                        {visible.length} of {groups.length} groups shown
                      </span>
                      <button
                        type="button"
                        onClick={() => filter("")}
                        className={textLink + " py-1"}
                      >
                        Clear search
                      </button>
                    </div>
                  )}
                  {!visible.length && (
                    <Empty>
                      No records match this search. Try another name or
                      filename.
                    </Empty>
                  )}
                  {visible.slice(0, shown).map(({ cluster, rank, records }) => (
                    <MatchGroup
                      key={cluster.id + "-" + window_}
                      rank={rank}
                      submissions={cluster.members.length}
                      rows={records}
                      runBySubmission={runBySubmission}
                    />
                  ))}
                  {visible.length > shown && (
                    <button
                      type="button"
                      className={actionLink + " mt-3"}
                      onClick={() => setShown(shown + 12)}
                    >
                      Show more groups ({visible.length - shown} remaining)
                    </button>
                  )}
                </>
              )}
            </div>
            <aside className="min-w-0 space-y-5 text-[13px]">
              {frequent.length > 0 && (
                <section>
                  <h2 className={heading}>Most frequently matched files</h2>
                  <p className="mt-1 text-ink-muted">
                    Choose a filename to search the records.
                  </p>
                  <ul
                    className="mt-2 divide-y divide-line"
                    aria-label="Shared files by number of matches"
                  >
                    {frequent.map(([path, count]) => (
                      <li key={path}>
                        <button
                          type="button"
                          className="flex min-h-10 w-full items-center justify-between gap-2 py-2 text-start hover:text-accent"
                          onClick={() => filter(path)}
                        >
                          <bdi className="min-w-0 font-mono text-xs" dir="ltr">
                            {path}
                          </bdi>
                          <span className="shrink-0 font-medium tabular-nums">
                            {count}
                            <span className="sr-only"> matches</span>
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {cohort.error && (
                <ErrorNote
                  error={cohort.error}
                  onRetry={() => void cohort.mutate()}
                />
              )}
              {!!cohortIntegrity.length && (
                <section>
                  <h2 className={heading}>Assignment findings</h2>
                  <p className="mt-1 text-ink-muted">
                    Across all runs for this assignment
                  </p>
                  <ul className="mt-2 divide-y divide-line">
                    {cohortIntegrity.map((row) => (
                      <li key={row.key} className="space-y-1.5 py-2">
                        <div className="flex items-center justify-between gap-2">
                          <span
                            className="font-medium capitalize"
                            title={row.key}
                          >
                            {row.key
                              .replace("integrity.", "")
                              .replaceAll("_", " ")}
                          </span>
                          <span className="font-semibold tabular-nums">
                            {row.count}
                          </span>
                        </div>
                        <SeverityBadge severity={row.severity} />
                        <p className="leading-relaxed text-ink-muted">
                          {row.example}
                        </p>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {!!groups.length && (
                <div className="flex gap-2 border-t border-line pt-3 leading-relaxed text-ink-muted">
                  <Info size={16} aria-hidden className="mt-0.5 shrink-0" />
                  <p>
                    Two submissions can belong to the same group through a third
                    submission. Use the file pairs to check direct matches.
                    Compare runs uses the other submission’s most recent finding
                    in this window.
                  </p>
                </div>
              )}
            </aside>
          </div>
        </>
      )}
    </div>
  );
}
