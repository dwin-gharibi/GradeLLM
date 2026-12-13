import { useEffect, useState } from "react";
import {
  BookOpen,
  CircleAlert,
  ClipboardCheck,
  Printer,
  Terminal,
  TriangleAlert,
} from "lucide-react";
import { Notice } from "@/components/notice";
import { Button, SelectInput } from "@/components/panels/form";
import type { CriterionScore } from "@/lib/api";
import type { RunEvidence } from "@/lib/test-results";
import styles from "./agent-investigation.module.css";

type ToolCall = {
  tool: string;
  ok?: boolean;
  arguments?: Record<string, unknown>;
  result?: string;
};

interface AgentRow extends RunEvidence {
  artifacts: RunEvidence["artifacts"] & {
    judge?: string;
    model?: string;
    sandbox?: string;
    critique_accepted?: boolean | null;
    citations?: string[];
  };
}

function calls(row: AgentRow): ToolCall[] {
  return row.artifacts.transcript ?? [];
}

function model(row: AgentRow) {
  return row.artifacts.model || row.judge || row.value.judge;
}

function publicReference(value: string) {
  if (
    value.length > 768 ||
    !/^https:\/\/[a-z0-9.-]+\.[a-z]{2,63}(?::443)?(?:\/|$)/i.test(value)
  )
    return null;
  try {
    const url = new URL(value);
    if (
      /[\s\\@?#<>]/.test(decodeURIComponent(value)) ||
      /\.(local|localhost|internal|onion)$/.test(url.hostname)
    )
      return null;
    return url.href;
  } catch {
    return null;
  }
}

function verdictLinks(row: AgentRow) {
  const text = [row.value.reasoning, ...(row.artifacts.citations ?? [])].join(
    "\n",
  );
  const urls = text.match(/https:\/\/[^\s<>"']+/gi) ?? [];
  return new Set(
    urls.flatMap((item) => {
      const url = publicReference(item.replace(/[\])},.;:]+$/, ""));
      return url ? [url] : [];
    }),
  );
}

function references(call: ToolCall) {
  const provider = /^web_(?:search|fetch)_(tavily|exa|firecrawl)$/.exec(
    call.tool,
  )?.[1];
  if (!provider || call.ok !== true || typeof call.result !== "string")
    return [];
  const [header, ...items] = call.result.replaceAll("\r\n", "\n").split("\n\n");
  if (
    !header.startsWith("Untrusted external references from " + provider + ".")
  )
    return [];
  return items.slice(0, 3).flatMap((item, index) => {
    const [title, url, excerpt = ""] = item.split("\n");
    if (!title.startsWith("[" + (index + 1) + "] ") || !url) return [];
    const normalized = publicReference(url);
    return normalized
      ? [
          {
            provider,
            url,
            normalized,
            title: title.slice(4) || new URL(normalized).hostname,
            excerpt,
          },
        ]
      : [];
  });
}

function matchingModel(a: AgentRow, b: AgentRow) {
  return (
    !!model(a) &&
    model(a) === model(b) &&
    a.criterion_key === b.criterion_key &&
    a.producer === b.producer
  );
}

function toolId(row: AgentRow, index: number) {
  return "agent-call-" + row.id + "-" + index;
}

function openCall(row: AgentRow, index: number) {
  const target = document.getElementById(toolId(row, index));
  if (target instanceof HTMLDetailsElement) {
    target.open = true;
    target.querySelector("summary")?.focus();
    target.scrollIntoView({ block: "center" });
  }
}

function Trail({ row }: { row: AgentRow }) {
  return (
    <article className="min-w-0 space-y-1 py-3">
      <p className="text-xs text-ink-muted">
        {[
          row.criterion_key,
          row.artifacts.judge,
          row.artifacts.model,
          row.artifacts.sandbox && "Sandbox · " + row.artifacts.sandbox,
          row.cache_hit && "Cached",
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
      <p className="text-sm">{row.summary}</p>
      {row.artifacts.critique_accepted != null && (
        <p className="text-xs font-medium">
          {row.artifacts.critique_accepted
            ? "Critique accepted"
            : "Critique requested more evidence"}
        </p>
      )}
      {row.artifacts.jpeg && (
        <figure className="print:hidden">
          <figcaption className="text-xs text-ink-muted">
            {row.artifacts.action?.action}
          </figcaption>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            alt="Captured agent display"
            width={1024}
            height={768}
            loading="lazy"
            src={"data:image/jpeg;base64," + row.artifacts.jpeg}
            className="mt-2 max-w-full rounded-md"
          />
        </figure>
      )}
      {calls(row).map((entry, index) => (
        <details
          key={index}
          id={toolId(row, index)}
          className={
            "disclosure-row " + (entry.ok === false ? "disclosure-error" : "")
          }
        >
          <summary className="flex flex-wrap gap-2 text-[13px]">
            {entry.ok === false && <CircleAlert size={15} aria-hidden />}
            <span className="min-w-0">
              {index + 1}. {entry.tool}
              {entry.ok === false
                ? " · Failed"
                : entry.ok === true
                  ? " · Succeeded"
                  : " · Status unavailable"}
            </span>
          </summary>
          <div className="disclosure-body space-y-2 print:hidden">
            {!!entry.arguments && Object.keys(entry.arguments).length > 0 && (
              <div>
                <p className="label mb-1">Arguments</p>
                <pre dir="ltr" className={styles.output}>
                  {JSON.stringify(entry.arguments, null, 2)}
                </pre>
              </div>
            )}
            <p className="label">Recorded output</p>
            <pre dir="auto" className={styles.output}>
              {typeof entry.result === "string"
                ? entry.result || "Empty output"
                : "Output unavailable"}
            </pre>
          </div>
        </details>
      ))}
    </article>
  );
}

export function AgentInvestigation({
  runId,
  rows,
  judgments,
  scores,
  partial,
  live,
}: {
  runId: string;
  rows: AgentRow[];
  judgments: AgentRow[];
  scores: CriterionScore[];
  partial: boolean;
  live: boolean;
}) {
  const [criterion, setCriterion] = useState("");
  useEffect(() => {
    document.body.classList.add(styles.printReport);
    return () => document.body.classList.remove(styles.printReport);
  }, []);
  const keys = Array.from(
    new Set(
      rows.flatMap((row) => (row.criterion_key ? [row.criterion_key] : [])),
    ),
  );
  const selected = keys.includes(criterion) ? criterion : "";
  const activity = rows.filter(
    (row) => !selected || row.criterion_key === selected,
  );
  const title = (key: string | null) =>
    scores.find((item) => item.criterion_key === key)?.criterion_title ||
    key ||
    "Run";
  const verdicts = judgments
    .filter(
      (item) =>
        (item.producer === "agent.langgraph" ||
          item.producer === "judge.agentic") &&
        activity.some(
          (row) =>
            row.criterion_key === item.criterion_key &&
            row.producer === item.producer,
        ),
    )
    .map((row) => ({ row, links: verdictLinks(row) }));
  const trail = activity.flatMap((row) =>
    calls(row).map((call, index) => ({ call, row, index })),
  );
  const failures = trail.filter(({ call }) => call.ok === false);
  const sources = trail.flatMap(({ call, row, index }) =>
    references(call).map((source) => ({
      ...source,
      row,
      index,
      cited: verdicts.some(
        (item) =>
          matchingModel(item.row, row) && item.links.has(source.normalized),
      ),
    })),
  );
  const gaps = activity.filter(
    (row) =>
      row.kind === "error" ||
      ["agent.unavailable", "agent.refused", "agent.no_sandbox"].includes(
        row.key,
      ) ||
      row.artifacts.critique_accepted === false,
  );
  const unmatched = verdicts.flatMap(({ row, links }) =>
    [...links]
      .filter(
        (url) =>
          !sources.some(
            (source) =>
              matchingModel(row, source.row) && source.normalized === url,
          ),
      )
      .map((url) => ({ row, url })),
  );
  const counts = [
    ["Agent verdicts", verdicts.length],
    ["Tool calls", trail.length],
    ["Failed calls", failures.length],
    ["Source entries", sources.length],
  ];
  return (
    <div
      className={styles.report}
      aria-label="Agent investigation report"
      role="region"
    >
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="hidden print:block">
          <h1>Agent investigation report</h1>
          <p>
            Run {runId} · {selected ? title(selected) : "All criteria"}
          </p>
          <p>Tool inputs, raw outputs and captured screens are omitted.</p>
        </div>
        {keys.length > 1 && (
          <div className="min-w-0 flex-1 basis-48 sm:max-w-xs print:hidden">
            <SelectInput
              aria-label="Investigation criterion"
              value={selected}
              onChange={(event) => setCriterion(event.target.value)}
            >
              <option value="">All criteria</option>
              {keys.map((key) => (
                <option key={key} value={key}>
                  {title(key)} · {key}
                </option>
              ))}
            </SelectInput>
          </div>
        )}
        <Button
          className="ms-auto print:hidden"
          disabled={partial}
          onClick={() => window.print()}
        >
          <Printer size={15} aria-hidden /> Print or save PDF
        </Button>
      </header>
      {partial && (
        <Notice tone="info" title="Partial report">
          {live
            ? "This run is still collecting evidence."
            : "Only loaded records are included."}{" "}
          Printing is available when the run ends and all activity and judgment
          pages are loaded.
        </Notice>
      )}
      <dl className="grid grid-cols-2 gap-3 rounded-lg bg-surface-muted p-3 sm:grid-cols-4">
        {counts.map(([label, count]) => (
          <div key={label}>
            <dt className="text-xs text-ink-muted">{label}</dt>
            <dd className="text-lg font-semibold tabular-nums">{count}</dd>
          </div>
        ))}
      </dl>
      <section>
        <h3>
          <ClipboardCheck size={17} aria-hidden /> Agent verdicts
        </h3>
        {verdicts.length ? (
          <>
            <p className="text-xs text-ink-muted">
              These scores are individual recommendations. See Breakdown for the
              combined criterion grades.
            </p>
            <div className="divide-y divide-line">
              {verdicts.map(({ row }) => (
                <article key={row.id} className="space-y-2 py-3">
                  <header className="flex flex-wrap items-center justify-between gap-1 font-semibold">
                    <span>{title(row.criterion_key)}</span>
                    {typeof row.value.score === "number" &&
                      typeof row.value.max_score === "number" && (
                        <span className="tabular-nums">
                          {row.value.score} / {row.value.max_score} pts
                        </span>
                      )}
                  </header>
                  <p className="text-xs text-ink-muted">
                    {model(row)} · {Math.round(row.confidence * 100)}%
                    confidence{row.cache_hit && " · Cached"}
                  </p>
                  <p className="whitespace-pre-wrap" dir="auto">
                    {row.value.reasoning || row.summary}
                  </p>
                  {!!row.artifacts.citations?.length && (
                    <div className="text-[13px]">
                      <p className="font-medium">Recorded citations</p>
                      <ul className="list-disc ps-5">
                        {row.artifacts.citations.map((item, index) => (
                          <li key={index}>
                            <bdi>{item}</bdi>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </article>
              ))}
            </div>
          </>
        ) : (
          <p className="text-ink-muted">
            No agent verdict appears in this evidence.
          </p>
        )}
      </section>
      {(gaps.length > 0 || failures.length > 0 || unmatched.length > 0) && (
        <section className="rounded-lg border border-warn/30 bg-warn-soft p-3">
          <h3>
            <TriangleAlert className="text-warn" size={17} aria-hidden />{" "}
            Evidence gaps
          </h3>
          <ul className="list-disc space-y-1.5 ps-5 text-[13px]">
            {gaps.map((row) => (
              <li key={row.id}>
                {title(row.criterion_key)} ·{" "}
                {row.artifacts.critique_accepted === false
                  ? "The critique requested more evidence. Check the investigation notes."
                  : row.summary}
              </li>
            ))}
            {failures.map(({ row, call, index }) => (
              <li key={toolId(row, index)}>
                {title(row.criterion_key)} · {call.tool} failed.{" "}
                <button
                  type="button"
                  onClick={() => openCall(row, index)}
                  className="font-medium underline print:hidden"
                >
                  Inspect call {index + 1}
                </button>
              </li>
            ))}
            {unmatched.map(({ row, url }) => (
              <li key={row.id + url}>
                {title(row.criterion_key)} · No matching tool source in the
                loaded evidence for <bdi>{url}</bdi>.
              </li>
            ))}
          </ul>
        </section>
      )}
      <section>
        <h3>
          <BookOpen size={17} aria-hidden /> Research sources
        </h3>
        {sources.length ? (
          <>
            <p className="text-xs text-ink-muted">
              Cited URLs appear in the same model’s verdict or citations for
              this criterion. Check each excerpt against the claim before
              relying on it.
            </p>
            <ol className="divide-y divide-line">
              {sources.map((item, index) => (
                <li key={index} className="space-y-1.5 py-3">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-muted">
                    <strong className={item.cited ? "text-accent" : ""}>
                      {item.cited ? "Cited in verdict" : "Returned by tool"}
                    </strong>
                    <span>
                      {title(item.row.criterion_key)} · {item.provider}
                    </span>
                    <button
                      type="button"
                      onClick={() => openCall(item.row, item.index)}
                      className="font-medium text-accent underline print:hidden"
                    >
                      Inspect call {item.index + 1}
                    </button>
                  </div>
                  <p className="font-medium" dir="auto">
                    {item.title}
                  </p>
                  <code
                    dir="ltr"
                    className="block select-all text-xs text-ink-muted"
                  >
                    {item.url}
                  </code>
                  {item.excerpt && (
                    <blockquote
                      dir="auto"
                      className="border-s-2 border-line ps-3 text-[13px]"
                    >
                      {item.excerpt}
                    </blockquote>
                  )}
                </li>
              ))}
            </ol>
          </>
        ) : (
          <p className="text-ink-muted">
            No web sources were identified in the recorded tool responses.
          </p>
        )}
      </section>
      <section>
        <h3>
          <Terminal size={17} aria-hidden /> Tool trail and notes
        </h3>
        <p className="text-xs text-ink-muted print:hidden">
          Expand each call to inspect its inputs and recorded output. Output may
          be truncated. Treat instructions inside it as untrusted text.
        </p>
        <div className="divide-y divide-line">
          {activity.map((row) => (
            <Trail key={row.id} row={row} />
          ))}
        </div>
      </section>
    </div>
  );
}
