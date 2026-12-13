"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowLeftRight,
  ArrowUpRight,
  ChartNoAxesColumn,
  ChevronDown,
  CircleAlert,
  CircleCheck,
  ClipboardCheck,
  Clock3,
  Copy,
  FileBox,
  FileSearch,
  FileText,
  Flag,
  History,
  Link2,
  ListFilter,
  RefreshCw,
  Search,
  SearchX,
  StickyNote,
  Target,
  X,
  type LucideIcon,
} from "lucide-react";

import { SceneHeader } from "@/components/extension-header";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import {
  activeRun,
  linkSelection,
  runLabel,
  useInspectorRuns,
  useInspectorTimeline,
  type RunChoice,
} from "@/components/panels/inspector-runs";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import {
  fetcher,
  type EvidenceKind,
  type Me,
  type Modality,
  type TimelineEntry,
} from "@/lib/api";
import { workerTask } from "@/lib/worker-tasks";
import styles from "./evidence.module.css";

const sources: Record<Modality, string> = {
  execution: "Test execution",
  static: "Static analysis",
  rule: "Rule check",
  judge: "Judge evidence",
  vision: "Visual analysis",
  external: "External service",
  human: "Human review",
  derived: "Derived result",
};

const kinds: Record<EvidenceKind, [string, LucideIcon]> = {
  metric: ["Metric", ChartNoAxesColumn],
  observation: ["Observation", FileSearch],
  violation: ["Violation", Flag],
  satisfaction: ["Satisfied rule", CircleCheck],
  judgment: ["Judgment", ClipboardCheck],
  artifact: ["Artifact", FileBox],
  error: ["Error", CircleAlert],
  annotation: ["Annotation", StickyNote],
};
const pageSize = 25;
const defaults = {
  query: "",
  modality: "",
  kind: "",
  sort: "time",
  deterministicOnly: false,
  focus: "",
};
type Related = {
  field: "asset" | "producer" | "criterion" | "id" | "key";
  value: string;
};
const relatedLabels = {
  asset: "File",
  producer: "Source",
  criterion: "Criterion",
  id: "Linked observation",
  key: "Evidence key",
};

function readable(value: string) {
  return value.replace(/[._-]/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function producerName(producer: string) {
  const id = producer.split("@")[0];
  return workerTask(id)?.[0] ?? readable(id);
}

function issue(row: TimelineEntry) {
  return row.kind === "error" || row.kind === "violation";
}

function uncertain(row: TimelineEntry) {
  return row.confidence < 0.5;
}

export default function EvidencePage() {
  return (
    <Suspense fallback={<Loading />}>
      <EvidenceExplorer />
    </Suspense>
  );
}

function EvidenceExplorer() {
  const runs = useInspectorRuns();
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const params = useSearchParams();
  const runId = params.get("run") || null;
  const observation = params.get("observation");
  const evidenceKey = params.get("key");
  const [filters, setFilters] = useState(defaults);
  const [localFilter, setRelated] = useState<Related | null>(null);
  const related = useMemo<Related | null>(() => {
    if (observation) return { field: "id", value: observation };
    if (evidenceKey) return { field: "key", value: evidenceKey };
    return localFilter;
  }, [observation, evidenceKey, localFilter]);
  const [limit, setLimit] = useState(pageSize);
  const resultRef = useRef<HTMLDivElement>(null);
  const active = runId ?? runs.options[0]?.id ?? null;
  useEffect(() => {
    if (!runId && active) linkSelection({ run: active });
  }, [active, runId]);
  const selected = runs.options.find((run) => run.id === active);
  const runPath = active ? "/runs/" + encodeURIComponent(active) : "";
  const needsDetail =
    active && !runs.isLoading && (!selected || activeRun(selected));
  const linked = useSWR<RunChoice>(
    needsDetail ? runPath + "/" : null,
    fetcher,
    { refreshInterval: (current) => (activeRun(current) ? 5000 : 0) },
  );
  const run = linked.data ?? selected;
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const mayReadSubmission = [
    "*",
    "submission.read",
    "submission.read_own",
  ].some((name) => permissions.includes(name));
  const timeline = useInspectorTimeline(active, run);
  const { query, modality, kind, deterministicOnly, sort, focus } = filters;
  const filtering = Boolean(
    query || deterministicOnly || modality || kind || focus || related,
  );

  function change(values: Partial<typeof defaults>) {
    setFilters({ ...filters, ...values });
    setLimit(pageSize);
  }

  function focusOn(value: Related | null) {
    setFilters(defaults);
    setRelated(value);
    setLimit(pageSize);
    linkSelection({ key: "", observation: "" });
    resultRef.current?.focus({ preventScroll: true });
    resultRef.current?.scrollIntoView({ block: "start" });
  }

  const matches = useMemo(() => {
    const rows = Array.isArray(timeline.data) ? timeline.data : [];
    const terms = query.trim().toLowerCase().split(/\s+/);
    const result = rows.filter((row) => {
      if (related && row[related.field] !== related.value) return false;
      if (deterministicOnly && !row.is_deterministic) return false;
      if (modality && row.modality !== modality) return false;
      if (kind && row.kind !== kind) return false;
      if (!query.trim()) return true;
      const text = [
        row.key,
        readable(row.key),
        row.summary,
        row.asset,
        row.criterion,
        row.producer,
        producerName(row.producer),
        row.step,
        row.kind,
        row.modality,
        sources[row.modality],
        row.severity,
      ]
        .join(" ")
        .toLowerCase();
      return terms.every((term) => text.includes(term));
    });
    if (sort === "confidence")
      result.sort((a, b) => a.confidence - b.confidence);
    if (sort === "duration")
      result.sort((a, b) => b.duration_ms - a.duration_ms);
    if (sort === "latest") result.reverse();
    return result;
  }, [timeline.data, deterministicOnly, modality, kind, query, sort, related]);
  const flagged = matches.filter(issue);
  const low = matches.filter(uncertain);
  const filtered =
    focus === "issues" ? flagged : focus === "low" ? low : matches;
  const total = Array.isArray(timeline.data) ? timeline.data.length : 0;
  const views = [
    { id: "", title: "All", count: matches.length },
    { id: "issues", title: "Violations & errors", count: flagged.length },
    { id: "low", title: "Below 50% confidence", count: low.length },
  ];

  if (runs.error)
    return <ErrorNote error={runs.error} onRetry={() => void runs.mutate()} />;
  if (runs.isLoading) return <Loading />;

  return (
    <div className="mx-auto min-w-0 max-w-[1240px] space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="inspect">
        <h1 className="text-2xl font-semibold tracking-tight">
          Evidence explorer
        </h1>
        <p className="mt-1.5 text-ink-muted">
          Trace each finding back to the file, rubric criterion or check that
          produced it.
        </p>
        {active && (
          <div className={styles.runPicker}>
            <label htmlFor="evidence-run">Run</label>
            <SelectInput
              id="evidence-run"
              value={active}
              onChange={(event) => {
                setFilters(defaults);
                setLimit(pageSize);
                setRelated(null);
                linkSelection({
                  run: event.target.value,
                  observation: "",
                  key: "",
                });
              }}
            >
              {!selected && (
                <option value={active}>
                  {run
                    ? runLabel(run)
                    : active.slice(0, 8) +
                      (linked.error ? " · unavailable" : " · linked")}
                </option>
              )}
              {runs.options.map((item) => (
                <option key={item.id} value={item.id}>
                  {runLabel(item.id === active && run ? run : item)}
                </option>
              ))}
            </SelectInput>
            <div className={styles.links}>
              <Link href={runPath}>
                Open the run <ArrowUpRight size={15} aria-hidden />
              </Link>
              {mayReadSubmission && run?.submission && (
                <Link
                  href={"/submissions?id=" + encodeURIComponent(run.submission)}
                >
                  <FileText size={15} aria-hidden /> View submission
                </Link>
              )}
              {runs.options.length > 1 && (
                <Link href={"/compare?left=" + encodeURIComponent(active)}>
                  <ArrowLeftRight size={15} aria-hidden /> Compare
                </Link>
              )}
              {runs.hasMore && (
                <button
                  type="button"
                  disabled={runs.isValidating}
                  onClick={() => void runs.loadMore()}
                >
                  <History size={15} aria-hidden /> Load older runs
                </button>
              )}
            </div>
          </div>
        )}
      </SceneHeader>

      {linked.error && !timeline.error && (
        <ErrorNote
          error={linked.error}
          title="Couldn’t refresh the run details"
          onRetry={() => void linked.mutate()}
          retrying={linked.isValidating}
        />
      )}
      <div ref={resultRef} className={styles.results} tabIndex={-1}>
        <Card
          title={
            <span aria-live="polite">
              {timeline.error || timeline.isLoading
                ? "Observations"
                : `${filtered.length} of ${total} observations`}
            </span>
          }
          action={
            <Button
              disabled={
                runs.isValidating ||
                timeline.isValidating ||
                linked.isValidating
              }
              onClick={() => {
                void runs.mutate();
                if (active) void timeline.mutate();
                if (needsDetail) void linked.mutate();
              }}
            >
              <RefreshCw
                aria-hidden
                size={15}
                className={
                  timeline.isValidating ? "motion-safe:animate-spin" : undefined
                }
              />
              Refresh
            </Button>
          }
        >
          {active && !timeline.error && (total > 0 || filtering) && (
            <>
              <div className={styles.controls}>
                <div className="relative min-w-0">
                  <Search
                    size={16}
                    aria-hidden
                    className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
                  />
                  <TextInput
                    type="search"
                    value={query}
                    onChange={(event) => change({ query: event.target.value })}
                    placeholder="Find a file, criterion or observation"
                    aria-label="Filter evidence"
                    className="ps-9"
                  />
                </div>
                <SelectInput
                  aria-label="Modality"
                  value={modality}
                  onChange={(event) => change({ modality: event.target.value })}
                >
                  <option value="">All sources</option>
                  {Object.entries(sources).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </SelectInput>
                <SelectInput
                  aria-label="Kind"
                  value={kind}
                  onChange={(event) => change({ kind: event.target.value })}
                >
                  <option value="">All kinds</option>
                  {Object.entries(kinds).map(([value, [label]]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </SelectInput>
                <SelectInput
                  aria-label="Observation order"
                  value={sort}
                  onChange={(event) => change({ sort: event.target.value })}
                >
                  <option value="time">Timeline order</option>
                  <option value="latest">Newest first</option>
                  <option value="confidence">Lowest confidence</option>
                  <option value="duration">Longest duration</option>
                </SelectInput>
              </div>
              {related && (
                <button
                  type="button"
                  className={styles.related}
                  onClick={() => focusOn(null)}
                >
                  <ListFilter size={15} aria-hidden />
                  {relatedLabels[related.field]}
                  {related.field !== "id" && (
                    <span>
                      {related.field === "producer"
                        ? producerName(related.value)
                        : related.value}
                    </span>
                  )}
                  <X size={15} aria-hidden />
                  <span className="sr-only">Remove filter</span>
                </button>
              )}
              <div className={styles.filters}>
                <div
                  className={styles.views}
                  role="group"
                  aria-label="Review findings"
                >
                  {views.map((view) => (
                    <button
                      key={view.id}
                      type="button"
                      aria-pressed={focus === view.id}
                      onClick={() => change({ focus: view.id })}
                    >
                      {view.title}
                      <span>{view.count}</span>
                    </button>
                  ))}
                </div>
                <label>
                  <input
                    type="checkbox"
                    checked={deterministicOnly}
                    onChange={(event) =>
                      change({ deterministicOnly: event.target.checked })
                    }
                  />
                  Deterministic only
                </label>
                {filtering && (
                  <button
                    type="button"
                    className={styles.clear}
                    onClick={() => focusOn(null)}
                  >
                    Clear filters
                  </button>
                )}
              </div>
            </>
          )}

          {timeline.error ? (
            <ErrorNote
              error={timeline.error}
              onRetry={() => void timeline.mutate()}
              retrying={timeline.isValidating}
            />
          ) : timeline.isLoading ? (
            <Loading />
          ) : !filtered.length ? (
            <div className={styles.empty}>
              {total ? (
                <SearchX size={22} aria-hidden />
              ) : (
                <FileSearch size={22} aria-hidden />
              )}
              <strong>
                {total ? "No observations match" : "No observations yet"}
              </strong>
              <p>
                {!active
                  ? "Start a grading run to collect evidence."
                  : total
                    ? "Clear filters or try another file, criterion or source."
                    : activeRun(run)
                      ? "This run is in progress. New evidence appears automatically."
                      : "No evidence has been recorded for this run."}
              </p>
              {related?.field === "id" && (
                <p>This observation may no longer be available.</p>
              )}
              {!active && (
                <Link href="/runs" className={styles.clear}>
                  View runs
                </Link>
              )}
            </div>
          ) : (
            <>
              <div aria-hidden className={styles.head}>
                <span>Observation</span>
                <span>Source</span>
                <span>Confidence</span>
              </div>
              <ul aria-label="Observations">
                {filtered.slice(0, limit).map((row) => (
                  <Observation
                    key={row.id + (related?.field === "id" ? ":linked" : "")}
                    row={row}
                    runId={active!}
                    expanded={related?.field === "id"}
                    onFilter={focusOn}
                  />
                ))}
              </ul>
              {filtered.length > limit && (
                <div className={styles.more}>
                  <Button onClick={() => setLimit(limit + pageSize)}>
                    Show more observations
                  </Button>
                  <span>
                    {limit} of {filtered.length} shown
                  </span>
                </div>
              )}
            </>
          )}
        </Card>
      </div>
    </div>
  );
}

function Observation({
  row,
  runId,
  expanded,
  onFilter,
}: {
  row: TimelineEntry;
  runId: string;
  expanded: boolean;
  onFilter: (related: Related) => void;
}) {
  const toast = useToast();
  const [open, setOpen] = useState(expanded);
  const [kind, Icon] = kinds[row.kind] ?? [readable(row.kind), FileSearch];
  const source = producerName(row.producer);
  const summary = row.summary.trim() || readable(row.key);
  const location = Object.entries(row.locator ?? {}).filter(
    ([field, value]) =>
      value != null &&
      value !== "" &&
      !(field === "path" && value === row.asset),
  );
  const links = (["asset", "criterion", "producer"] as const).filter(
    (field) => row[field],
  );
  const duration =
    row.duration_ms >= 1000
      ? (row.duration_ms / 1000).toLocaleString(undefined, {
          maximumFractionDigits: 2,
        }) + " s"
      : row.duration_ms + " ms";

  async function copy(link: boolean) {
    const url = new URL("/evidence", window.location.origin);
    url.searchParams.set("run", runId);
    url.searchParams.set("observation", row.id);
    try {
      await navigator.clipboard.writeText(link ? url.href : row.key);
      if (link)
        toast.success("Observation link copied", {
          body: "Only people with access to this run can open it.",
        });
      else toast.success("Evidence key copied");
    } catch (error) {
      toast.error("Copy unavailable", error);
    }
  }

  return (
    <li className={styles.row}>
      <details
        open={open}
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary className={"list-none " + styles.summary}>
          <span className={styles.icon} data-kind={row.kind}>
            <Icon size={18} strokeWidth={1.8} aria-hidden />
          </span>
          <span className={styles.finding}>
            <strong>{summary}</strong>
            <span className={styles.context}>
              <span>{kind}</span>
              {row.severity !== "info" && (
                <span className="text-warn">
                  {readable(row.severity)} severity
                </span>
              )}
              {row.asset && (
                <span>
                  <FileText size={13} aria-hidden />
                  <bdi>{row.asset}</bdi>
                </span>
              )}
              {row.criterion && (
                <span>
                  <Target size={13} aria-hidden />
                  {readable(row.criterion)}
                </span>
              )}
            </span>
          </span>
          <span className={styles.source}>
            <span>{source}</span>
            <span>{sources[row.modality] ?? readable(row.modality)}</span>
          </span>
          <span className={styles.confidence} data-low={uncertain(row)}>
            {(row.confidence * 100).toFixed(0)}% <span>confidence</span>
          </span>
          <ChevronDown className={styles.chevron} aria-hidden size={16} />
          <span className="sr-only">Source details</span>
        </summary>
        {open && (
          <div className={styles.details}>
            <dl>
              <div>
                <dt>Evidence key</dt>
                <dd>
                  <code dir="ltr">{row.key}</code>
                </dd>
              </div>
              <div>
                <dt>Source</dt>
                <dd>
                  <code dir="ltr">{row.producer}</code>
                </dd>
              </div>
              <div>
                <dt>Recorded</dt>
                <dd>
                  <time dateTime={row.at}>
                    {new Date(row.at).toLocaleString()}
                  </time>
                </dd>
              </div>
              {row.step && (
                <div>
                  <dt>Step</dt>
                  <dd>{row.step}</dd>
                </div>
              )}
              {row.criterion && (
                <div>
                  <dt>Criterion key</dt>
                  <dd>
                    <code dir="ltr">{row.criterion}</code>
                  </dd>
                </div>
              )}
              <div>
                <dt>Method</dt>
                <dd>
                  {row.is_deterministic
                    ? "Deterministic"
                    : sources[row.modality]}
                </dd>
              </div>
              {row.duration_ms > 0 && (
                <div>
                  <dt>Duration</dt>
                  <dd>
                    <Clock3 size={13} aria-hidden /> {duration}
                  </dd>
                </div>
              )}
              {Number(row.cost_usd) > 0 && (
                <div>
                  <dt>Recorded cost</dt>
                  <dd>{row.cost_usd} USD</dd>
                </div>
              )}
            </dl>
            {location.length > 0 && (
              <dl className={styles.locator}>
                {location.map(([field, value]) => (
                  <div key={field}>
                    <dt>{readable(field)}</dt>
                    <dd>
                      <code dir="auto">
                        {typeof value === "object"
                          ? JSON.stringify(value, null, 2)
                          : String(value)}
                      </code>
                    </dd>
                  </div>
                ))}
              </dl>
            )}
            <div className={styles.links}>
              <button type="button" onClick={() => void copy(true)}>
                <Link2 size={15} aria-hidden />
                Copy link
              </button>
              <button type="button" onClick={() => void copy(false)}>
                <Copy size={14} aria-hidden />
                Copy key
              </button>
              {links.map((field) => (
                <button
                  key={field}
                  type="button"
                  onClick={() => onFilter({ field, value: row[field]! })}
                >
                  <ListFilter size={14} aria-hidden />
                  Same {relatedLabels[field].toLowerCase()}
                </button>
              ))}
            </div>
          </div>
        )}
      </details>
    </li>
  );
}
