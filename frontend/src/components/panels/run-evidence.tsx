import { useState } from "react";
import { Terminal } from "lucide-react";
import useSWRInfinite from "swr/infinite";

import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type CriterionScore, type Paginated } from "@/lib/api";
import { AgentInvestigation } from "./agent-investigation";
import { VerdictDetail } from "./verdict-detail";
import {
  definedCases,
  reportedCases,
  type RunEvidence,
  type TestCase,
  type TestStatus,
} from "@/lib/test-results";

function useEvidence(
  runId: string,
  group: "tests" | "judgments" | "agents",
  live: boolean,
  criterion?: string,
  enabled = true,
) {
  const pages = useSWRInfinite<
    Paginated<RunEvidence> & { screen?: { jpeg: string } }
  >(
    (index, previous) => {
      if (!enabled || (previous && !previous.next)) return null;
      const query = new URLSearchParams({
        group,
        page: String(index + 1),
        page_size: "100",
      });
      if (criterion) query.set("criterion", criterion);
      return `/runs/${runId}/evidence/?${query}`;
    },
    fetcher,
    { refreshInterval: live ? 4000 : 0, revalidateAll: live },
  );
  const rows = pages.data?.flatMap((page) => page.results) ?? [];
  const more = pages.data?.at(-1)?.next ? (
    <button
      type="button"
      className="mt-3 rounded-md border border-line px-3 py-2 text-sm text-accent"
      disabled={pages.isValidating}
      onClick={() => pages.setSize(pages.size + 1)}
    >
      Load more evidence ({rows.length} of {pages.data[0].count})
    </button>
  ) : null;
  return {
    rows,
    screen: pages.data?.[0]?.screen,
    more,
    loading: pages.isLoading,
    error: pages.error,
  };
}

const points = (value: number) => Number(value.toFixed(4)).toString();
function Streams({ data }: { data: { stdout?: string; stderr?: string } }) {
  return (["stdout", "stderr"] as const).map((stream) =>
    data[stream] ? (
      <div key={stream} className="mt-3 min-w-0">
        <div className="label mb-1">{stream}</div>
        <pre
          dir="ltr"
          className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-surface-sunken p-3 font-mono text-xs leading-relaxed"
        >
          {data[stream]}
        </pre>
      </div>
    ) : null,
  );
}

function CaseRow({ item }: { item: TestCase }) {
  const expandable = !!(
    item.detail ||
    item.stdout ||
    item.stderr ||
    item.exit_code !== undefined
  );
  const label = (
    <>
      <span
        className={`rounded-md px-2 py-1 text-xs font-medium ${item.status === "Passed" ? "bg-ok-soft text-ok" : item.status === "Failed" ? "bg-bad-soft text-bad" : "bg-surface-sunken text-ink-muted"}`}
      >
        {item.status}
      </span>
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
        <span className="block font-medium">{item.name}</span>
        <span className="block text-xs text-ink-muted">
          {item.suite}
          {item.criterion && ` · ${item.criterion}`}
          {item.cached ? " · Cached" : ""}
        </span>
      </span>
      <span className="text-end tabular-nums">
        {item.points !== undefined && item.awarded !== undefined && (
          <strong className="block">
            {points(item.awarded)} / {points(item.points)} pts
          </strong>
        )}
        {item.duration_ms !== undefined && (
          <span className="text-xs text-ink-muted">{item.duration_ms} ms</span>
        )}
      </span>
    </>
  );
  const style = "flex flex-wrap items-center gap-3 py-3 text-[13px]";
  if (!expandable) return <div className={style}>{label}</div>;
  return (
    <details className="disclosure-row">
      <summary className={style}>{label}</summary>
      <div className="disclosure-body text-sm leading-relaxed">
        {item.detail && <p>{item.detail}</p>}
        {!item.hidden && (
          <>
            {item.status !== "Skipped" && item.exit_code !== undefined && (
              <p className="mt-1 text-xs text-ink-muted">
                {item.timed_out ? "Timed out" : `Exit code ${item.exit_code}`}
              </p>
            )}
            <Streams data={item} />
          </>
        )}
      </div>
    </details>
  );
}

export function RunTests({
  runId,
  live,
  scores,
}: {
  runId: string;
  live: boolean;
  scores: CriterionScore[];
}) {
  const { rows, error, loading, more } = useEvidence(runId, "tests", live);
  const [filter, setFilter] = useState<"All" | TestStatus>("All");
  const [search, setSearch] = useState("");
  if (error) return <ErrorNote error={error} />;
  if (loading) return <Loading />;
  if (!rows.length)
    return (
      <Empty>
        {live
          ? "Waiting for test results."
          : "No test results were recorded for this run."}
      </Empty>
    );
  const defined = definedCases(rows);
  const output = rows.find((r) => r.key === "tests.output");
  const metrics = new Map(rows.map((row) => [row.key, row.value.value]));
  const cases = [
    ...defined,
    ...reportedCases(
      [output?.artifacts.stdout, output?.artifacts.stderr].join("\n"),
    ),
  ];
  const visible = cases.filter(
    (c) =>
      (filter === "All" || c.status === filter) &&
      [c.name, c.suite, c.criterion]
        .join(" ")
        .toLowerCase()
        .includes(search.trim().toLowerCase()),
  );
  const notices = rows.filter(
    (row) =>
      !row.key.startsWith("tests.defined.case.") &&
      row.key !== "tests.output" &&
      ![
        "tests.passed",
        "tests.failed",
        "tests.duration_ms",
        "tests.skipped",
        "tests.all_passed",
        "tests.pass_ratio",
      ].includes(row.key) &&
      row.kind !== "metric",
  );
  const weighted = scores.filter((s) =>
    s.breakdown.modalities.some(
      (m) => m.modality === "execution" && m.weight > 0,
    ),
  );
  const awarded = defined.reduce((sum, row) => sum + (row.awarded ?? 0), 0);
  const possible = defined.reduce((sum, row) => sum + (row.points ?? 0), 0);
  return (
    <div className="space-y-4 [overflow-wrap:anywhere]">
      <Card
        title="Test results"
        subtitle={
          weighted.length
            ? `Execution evidence contributed to ${weighted.map((score) => score.criterion_title).join(", ")}.`
            : "Test points are separate from the rubric grade. No direct execution weight was applied."
        }
      >
        <div className="grid gap-3 sm:grid-cols-2">
          {output && (
            <section className="rounded-lg border border-line p-3 text-sm">
              <h3 className="label">Submission tests</h3>
              <p className="my-1.5 font-medium tabular-nums">
                {metrics.has("tests.passed")
                  ? `${metrics.get("tests.passed")} passed · ${metrics.get("tests.failed") ?? 0} failed · ${metrics.get("tests.skipped") ?? 0} skipped`
                  : "No complete test counts"}
              </p>
              <p className="text-xs text-ink-muted">
                Exit code {output.artifacts.exit_code} ·{" "}
                {metrics.get("tests.duration_ms") ?? "—"} ms
                {output.cache_hit ? " · Cached" : ""}
              </p>
            </section>
          )}
          {defined.length > 0 && (
            <section className="rounded-lg border border-line p-3 text-sm">
              <h3 className="label">
                Instructor tests{more ? " · loaded cases" : ""}
              </h3>
              <p className="my-1.5 font-medium tabular-nums">
                {points(awarded)} / {points(possible)} test points
              </p>
              <p className="text-xs text-ink-muted">
                {(["Passed", "Failed", "Skipped"] as const)
                  .map(
                    (status) =>
                      `${defined.filter((c) => c.status === status).length} ${status.toLowerCase()}`,
                  )
                  .join(" · ")}
              </p>
            </section>
          )}
        </div>
        {notices.map((row) => (
          <p key={row.id} className="mt-2 text-sm">
            {row.summary}
          </p>
        ))}
      </Card>
      {cases.length > 0 && (
        <Card
          title="Test cases"
          subtitle={`${visible.length} of ${cases.length} named results shown`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
            <input
              type="search"
              className="w-full rounded-md border border-line bg-surface px-3 py-2 text-sm sm:max-w-xs"
              aria-label="Search test cases"
              placeholder="Find a test or suite"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
            <div className="flex flex-wrap gap-1">
              {(["All", "Failed", "Passed", "Skipped"] as const).map(
                (status) => (
                  <button
                    type="button"
                    key={status}
                    aria-pressed={status === filter}
                    onClick={() => setFilter(status)}
                    className="rounded-md px-2 py-2 text-xs text-ink-muted hover:bg-surface-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
                  >
                    {status}
                  </button>
                ),
              )}
            </div>
          </div>
          {visible.length ? (
            <div className="divide-y divide-line">
              {visible.map((item, i) => (
                <CaseRow key={`${item.suite}-${item.name}-${i}`} item={item} />
              ))}
            </div>
          ) : (
            <Empty>No tests match these filters.</Empty>
          )}
        </Card>
      )}
      {output && (
        <details className="disclosure-row border-t border-line text-sm">
          <summary>
            <Terminal size={16} aria-hidden className="text-ink-muted" />
            Runner output
          </summary>
          <div className="disclosure-body">
            <code className="block text-xs">{output.artifacts.command}</code>
            <Streams data={output.artifacts} />
          </div>
        </details>
      )}
      {more}
    </div>
  );
}

export function Verdicts({
  runId,
  criterion,
  judge,
  live = false,
}: {
  runId: string;
  criterion: string;
  judge?: string;
  live?: boolean;
}) {
  const { rows, more, loading, error } = useEvidence(
    runId,
    "judgments",
    live,
    criterion,
  );
  if (error) return <ErrorNote error={error} />;
  if (loading) return <Loading />;
  const visible = judge
    ? rows.filter(
        (row) => (row.judge || row.value.judge || row.producer) === judge,
      )
    : rows;
  if (!visible.length)
    return (
      <>
        <Empty>
          {more
            ? "Load the next page to look for this judge."
            : live
              ? "Waiting for verdict evidence."
              : judge
                ? `No verdict evidence was found for ${judge} on ${criterion}. Check the evidence timeline for this run.`
                : "No individual verdicts were recorded for this criterion."}
        </Empty>
        {more}
      </>
    );
  return (
    <div className="divide-y divide-line">
      {visible.map((row) => (
        <VerdictDetail key={row.id} row={row} />
      ))}
      {more}
    </div>
  );
}

export function AgentActivity({
  runId,
  live,
  scores,
}: {
  runId: string;
  live: boolean;
  scores: CriterionScore[];
}) {
  const { rows, screen, more, loading, error } = useEvidence(
    runId,
    "agents",
    live,
  );
  const judgments = useEvidence(
    runId,
    "judgments",
    live,
    undefined,
    rows.some(
      (row) =>
        row.key.startsWith("agent.transcript.") ||
        row.key.startsWith("agent.graph."),
    ),
  );
  if (error) return <ErrorNote error={error} />;
  if (loading) return <Loading />;
  return (
    <Card
      title="Agent activity"
      subtitle="Review agent findings against the recorded tools, sources and limitations."
    >
      {screen?.jpeg && (
        <figure>
          <figcaption className="mb-1 text-xs text-ink-muted">
            Latest agent screenshot
          </figcaption>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            alt="Live agent display"
            src={`data:image/jpeg;base64,${screen.jpeg}`}
            className="w-full max-w-[1024px] rounded-md"
          />
        </figure>
      )}
      {rows.length === 0 && !screen && (
        <Empty>
          {live
            ? "Waiting for agent evidence."
            : "No agent activity was recorded."}
        </Empty>
      )}
      {judgments.loading && <Loading label="Loading agent verdicts" />}
      {judgments.error && <ErrorNote error={judgments.error} />}
      {rows.length > 0 && (
        <AgentInvestigation
          runId={runId}
          rows={rows}
          judgments={judgments.rows}
          scores={scores}
          partial={
            live ||
            !!more ||
            !!judgments.more ||
            judgments.loading ||
            !!judgments.error
          }
          live={live}
        />
      )}
      {more && (
        <div role="group" aria-label="Agent activity pages">
          {more}
        </div>
      )}
      {judgments.more && (
        <div role="group" aria-label="Judgment pages">
          Judgments · {judgments.more}
        </div>
      )}
    </Card>
  );
}
