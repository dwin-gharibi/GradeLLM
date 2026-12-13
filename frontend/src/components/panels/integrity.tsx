"use client";

import clsx from "clsx";
import Link from "next/link";
import useSWR from "swr";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  SeverityBadge,
} from "@/components/primitives";
import { fetcher, type Paginated } from "@/lib/api";
import type {
  EvidenceRow,
  IntegrityCluster,
  IntegrityMatch,
} from "@/lib/panels";

export function MatchTable({ matches }: { matches: IntegrityMatch[] }) {
  if (matches.length === 0)
    return <Empty>No file matched another submission.</Empty>;

  return (
    <table className="w-full text-xs">
      <caption className="sr-only">
        Files matched against other submissions
      </caption>
      <thead>
        <tr className="border-b border-line text-ink-muted">
          <th scope="col" className="py-1.5 text-start font-medium">
            File
          </th>
          <th scope="col" className="py-1.5 text-start font-medium">
            Matched
          </th>
          <th scope="col" className="py-1.5 text-end font-medium">
            Similarity
          </th>
        </tr>
      </thead>
      <tbody>
        {matches.map((match, index) => (
          <tr
            key={`${match.path}-${match.matched_submission}-${index}`}
            className="border-b border-line/60 last:border-0"
          >
            <td className="py-1.5 font-mono text-ink">{match.path}</td>
            <td className="py-1.5 text-ink-muted">
              {match.matched_learner ? (
                <span>{match.matched_learner}</span>
              ) : (
                <Link
                  href={`/submissions?submission=${match.matched_submission}`}
                  className="font-mono text-accent hover:underline"
                >
                  {match.matched_submission.slice(0, 8)}
                </Link>
              )}
              {match.matched_path !== match.path && (
                <span className="ms-2 font-mono text-ink-faint">
                  as {match.matched_path}
                </span>
              )}
            </td>
            <td className="py-1.5 text-end tabular-nums text-ink-muted">
              {match.similarity === undefined
                ? "identical"
                : `${(match.similarity * 100).toFixed(0)}%`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ClusterCard({
  cluster,
  rank,
}: {
  cluster: IntegrityCluster;
  rank: number;
}) {
  return (
    <Card
      title={`Group ${rank} · ${cluster.members.length} submissions`}
      subtitle={
        cluster.exact
          ? "At least one file is byte-identical across the group"
          : `Files up to ${(cluster.maxSimilarity * 100).toFixed(0)}% similar`
      }
      action={
        <span
          className={clsx(
            "rounded-md px-1.5 py-0.5 text-[10px] font-medium uppercase",
            cluster.exact ? "bg-bad-soft text-bad" : "bg-warn-soft text-warn",
          )}
        >
          {cluster.exact ? "identical" : "similar"}
        </span>
      }
      className={cluster.exact ? "border-bad/30" : undefined}
    >
      <div className="grid gap-5 md:grid-cols-2">
        <div>
          <div className="label">Members</div>
          <ul className="mt-1.5 space-y-1">
            {cluster.members.map((member) => (
              <li key={member.submissionId} className="text-sm">
                {member.runId ? (
                  <Link
                    href={`/runs/${member.runId}`}
                    className="text-accent hover:underline"
                  >
                    {member.learner || member.submissionId.slice(0, 8)}
                  </Link>
                ) : (
                  <span className="text-ink-muted">
                    {member.learner || (
                      <code className="font-mono text-xs">
                        {member.submissionId.slice(0, 8)}
                      </code>
                    )}
                  </span>
                )}
                {!member.runId && (
                  <span
                    className="ms-2 text-[11px] text-ink-faint"
                    title="Named by a match on another submission; its own run is outside the window read"
                  >
                    named by a match
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>

        <div>
          <div className="label">Shared files</div>
          <ul className="mt-1.5 space-y-1">
            {cluster.files.slice(0, 8).map((file) => (
              <li
                key={file.path}
                className="flex items-baseline justify-between gap-3 text-sm"
              >
                <code className="truncate font-mono text-xs text-ink">
                  {file.path}
                </code>
                <span className="shrink-0 text-xs tabular-nums text-ink-faint">
                  {file.occurrences} match{file.occurrences === 1 ? "" : "es"}
                  {file.exact && " · identical"}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[11px] text-ink-faint">
            {cluster.findings} integrity observation
            {cluster.findings === 1 ? "" : "s"} produced this group.
          </p>
        </div>
      </div>
    </Card>
  );
}

export function RunIntegrityPanel({ runId }: { runId: string }) {
  const { data, error, isLoading } = useSWR<
    Paginated<EvidenceRow> | EvidenceRow[]
  >(`/runs/${runId}/evidence/?kind=violation`, fetcher);

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;

  const rows = Array.isArray(data) ? data : data.results;
  const findings = rows.filter((row) => row.key.startsWith("integrity."));

  return (
    <Card
      title="Integrity"
      subtitle="Similarity against every other submission for this assignment"
    >
      {findings.length === 0 ? (
        <Empty>
          No file in this submission matched another for this assignment.
        </Empty>
      ) : (
        <div className="space-y-5">
          {findings.map((finding) => (
            <div key={finding.id}>
              <div className="flex flex-wrap items-center gap-2">
                <code className="font-mono text-xs text-ink">
                  {finding.key}
                </code>
                <SeverityBadge severity={finding.severity} />
                <span className="text-[11px] text-ink-faint">
                  {(finding.confidence * 100).toFixed(0)}% confidence ·{" "}
                  {finding.producer}
                </span>
              </div>
              <p className="mt-1 text-sm text-ink-muted">{finding.summary}</p>
              <div className="mt-2">
                <MatchTable matches={finding.artifacts?.matches ?? []} />
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
