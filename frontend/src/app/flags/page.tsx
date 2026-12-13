"use client";

import { SceneHeader } from "@/components/extension-header";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import clsx from "clsx";
import { Icon } from "@/components/icon";
import {
  Button,
  FormErrors,
  SelectInput,
  TextInput,
} from "@/components/panels/form";

import {
  Card,
  Empty,
  ErrorNote,
  Loading,
  SeverityBadge,
  Stat,
  relativeTime,
} from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { useAction } from "@/lib/use-action";
import {
  fetcher,
  integrity,
  type FlagCategory,
  type FlagState,
  type Me,
  type Paginated,
  type ReviewFlag,
  type ReviewFlagSummary,
} from "@/lib/api";

const STATE_LABELS: Record<FlagState, string> = {
  open: "Awaiting review",
  upheld: "Upheld",
  cleared: "Cleared",
  dismissed: "Dismissed",
};

const VERDICTS: {
  state: Exclude<FlagState, "open">;
  label: string;
  meaning: string;
  tone: "danger" | "ok" | "muted";
}[] = [
  {
    state: "upheld",
    label: "Uphold",
    meaning: "Record the finding. Check the grade’s release status separately.",
    tone: "danger",
  },
  {
    state: "cleared",
    label: "Clear",
    meaning:
      "The evidence supports the learner’s authorship. Remove the hold this flag placed on the grade.",
    tone: "ok",
  },
  {
    state: "dismissed",
    label: "Dismiss as noise",
    meaning: "A shared template or another benign pattern explains the match.",
    tone: "muted",
  },
];

function scoreTone(score: number): string {
  if (score >= 0.8) return "text-bad";
  if (score >= 0.55) return "text-warn";
  return "text-ink-muted";
}

function Signals({ flag }: { flag: ReviewFlag }) {
  if (!flag.signals?.length) return null;
  return (
    <details className="mt-3 text-xs text-ink-muted">
      <summary className="cursor-pointer py-2 text-[13px] font-medium text-accent">
        Review signals ({flag.signals.length})
      </summary>
      <ul className="max-h-72 space-y-2 overflow-auto">
        {flag.signals.map((signal, index) => (
          <li
            key={index}
            className="rounded-lg border border-line bg-surface-muted p-3"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <span className="font-mono text-ink">
                {signal.path ?? signal.matched_path ?? "—"}
              </span>
              {typeof signal.score === "number" && (
                <span className={scoreTone(signal.score)}>
                  {Math.round(signal.score * 100)}%
                </span>
              )}
              {typeof signal.similarity === "number" && (
                <span className={scoreTone(signal.similarity)}>
                  {Math.round(signal.similarity * 100)}% alike
                </span>
              )}
            </div>
            {signal.detail && <p className="mt-1">{signal.detail}</p>}
            {signal.signals?.length ? (
              <ul className="mt-1 list-disc pl-4">
                {signal.signals.map((inner, i) => (
                  <li key={i}>
                    {inner.detail}
                    {inner.lines?.length ? (
                      <span className="text-ink-faint">
                        {" "}
                        (line{inner.lines.length > 1 ? "s" : ""}{" "}
                        {inner.lines.join(", ")})
                      </span>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ul>
    </details>
  );
}

export default function FlagsPage() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const canDecide =
    permissions.includes("*") || permissions.includes("run.override");
  const [term, setTerm] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
      setSearch(term.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [term]);
  const [state, setState] = useState<FlagState | "all">("open");
  const [category, setCategory] = useState<FlagCategory | "all">("all");
  const [deciding, setDeciding] = useState<ReviewFlag | null>(null);
  const [verdict, setVerdict] = useState<Exclude<FlagState, "open">>("cleared");
  const [note, setNote] = useState("");
  const action = useAction<ReviewFlag>();

  const query = useMemo(() => {
    const params = new URLSearchParams();
    if (state !== "all") params.set("state", state);
    if (category !== "all") params.set("category", category);
    if (search) params.set("q", search);
    if (page > 1) params.set("page", String(page));
    const suffix = params.toString();
    return `/review-flags/${suffix ? `?${suffix}` : ""}`;
  }, [state, category, search, page]);

  const flags = useSWR<Paginated<ReviewFlag>>(query, fetcher, {
    refreshInterval: 30_000,
  });
  const summary = useSWR<ReviewFlagSummary>("/review-flags/summary/", fetcher, {
    refreshInterval: 30_000,
  });

  const rows = flags.data?.results ?? [];
  const chosen = VERDICTS.find((item) => item.state === verdict);
  const noteRequired = verdict === "upheld";

  function open(flag: ReviewFlag) {
    action.clearError();
    setDeciding(flag);
    setVerdict("cleared");
    setNote("");
  }

  async function decide() {
    if (!deciding) return;
    const result = await action.run(
      () => integrity.resolveFlag(deciding.id, verdict, note.trim()),
      {
        success: `Flag ${STATE_LABELS[verdict].toLowerCase()}.`,
        failure: "The flag could not be resolved.",
        revalidate: [
          (key: string) => key.startsWith("/review-flags"),
          (key: string) => key.startsWith("/review-queue"),
        ],
      },
    );
    if (result) {
      setDeciding(null);
      if (page > 1 && rows.length === 1 && state !== "all") setPage(page - 1);
    }
  }

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="flag" className="space-y-1">
        <h1 className="text-2xl font-semibold">Red flags</h1>
        <p className="max-w-3xl text-sm text-ink-muted">
          Review the supporting evidence before making a decision. A flag can
          delay release without changing a learner’s score.
        </p>
      </SceneHeader>

      <div className="grid gap-3 sm:grid-cols-3">
        <Stat
          label="Awaiting review"
          value={summary.data ? String(summary.data.open) : "—"}
        />
        <Stat
          label="Holding a grade"
          value={summary.data ? String(summary.data.blocking) : "—"}
        />
        <Stat
          label="AI authorship signals"
          value={
            summary.data ? String(summary.data.by_category.ai_authorship) : "—"
          }
        />
      </div>

      <section className="panel space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 basis-56">
            <Icon
              name="search"
              className="absolute start-3 top-2.5 text-ink-muted"
              size={16}
            />
            <TextInput
              aria-label="Search flags"
              type="search"
              placeholder="Find a learner, assignment or finding"
              className="ps-9"
              value={term}
              onChange={(e) => setTerm(e.target.value)}
            />
          </div>
          <div className="min-w-0">
            <SelectInput
              aria-label="Flag reason"
              value={category}
              onChange={(e) => {
                setCategory(e.target.value as FlagCategory | "all");
                setPage(1);
              }}
            >
              <option value="all">Any reason</option>
              {summary.data?.categories.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </SelectInput>
          </div>
          <Button
            disabled={flags.isValidating}
            onClick={() => {
              void flags.mutate();
              void summary.mutate();
            }}
          >
            <Icon name="history" size={15} /> Refresh
          </Button>
        </div>
        <div className="flex flex-wrap gap-2">
          {(["open", "upheld", "cleared", "dismissed", "all"] as const).map(
            (value) => (
              <button
                key={value}
                type="button"
                aria-pressed={state === value}
                onClick={() => {
                  setState(value);
                  setPage(1);
                }}
                className={clsx(
                  "rounded-lg border px-3 py-2 text-[13px] font-medium",
                  state === value
                    ? "border-accent/40 bg-accent-soft text-accent"
                    : "border-line text-ink-muted hover:border-accent/50",
                )}
              >
                {value === "all" ? "Everything" : STATE_LABELS[value]}
              </button>
            ),
          )}
        </div>
      </section>

      {summary.error ? <ErrorNote error={summary.error} /> : null}
      {flags.error ? <ErrorNote error={flags.error} /> : null}
      {flags.isLoading ? <Loading label="Reading the queue" /> : null}
      {!flags.error && !flags.isLoading && !rows.length ? (
        <Empty>
          {state === "open" && !search && category === "all"
            ? "No flags are awaiting review."
            : "No flags match. Clear the filters to see more results."}
        </Empty>
      ) : null}

      <div className="space-y-3">
        {rows.map((flag) => (
          <Card key={flag.id}>
            <div className="flex flex-wrap items-start justify-between gap-3 pt-4">
              <div className="min-w-0 flex-1 basis-80 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <SeverityBadge severity={flag.severity} />
                  {flag.blocks_release && (
                    <span className="text-xs font-medium text-warn">
                      Release held
                    </span>
                  )}
                  <span className="text-sm font-medium">{flag.learner}</span>
                  <span className="text-xs text-ink-muted">
                    {flag.assignment}
                  </span>
                  <span className="text-xs text-ink-faint">
                    {relativeTime(flag.created_at)}
                  </span>
                </div>
                <p className="max-w-3xl text-sm text-ink">{flag.summary}</p>
                <Signals flag={flag} />
              </div>
              <div className="flex max-w-full flex-wrap items-center gap-3 lg:flex-col lg:items-end">
                <span
                  className={clsx("font-mono text-lg", scoreTone(flag.score))}
                >
                  {Math.round(flag.score * 100)}%
                </span>
                <Link
                  href={`/runs/${flag.run}`}
                  className="text-xs text-ink-muted underline hover:text-ink"
                >
                  Read the submission
                </Link>
                {flag.state === "open" && canDecide ? (
                  <Button tone="primary" onClick={() => open(flag)}>
                    <Icon name="review" size={15} />
                    Decide
                  </Button>
                ) : (
                  <span className="text-xs text-ink-muted">
                    {STATE_LABELS[flag.state]}
                    {flag.reviewer ? ` by ${flag.reviewer}` : ""}
                  </span>
                )}
              </div>
            </div>
            {flag.resolution_note ? (
              <p className="mt-3 border-t border-line pt-3 text-xs text-ink-muted">
                {flag.resolution_note}
              </p>
            ) : null}
          </Card>
        ))}
      </div>

      {(flags.data?.next || flags.data?.previous || page > 1) && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <Button disabled={page === 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          Page {page}
          <Button
            disabled={!flags.data?.next}
            onClick={() => setPage(page + 1)}
          >
            Next
          </Button>
        </div>
      )}
      <Dialog
        open={Boolean(deciding)}
        onClose={() => setDeciding(null)}
        dismissable={!action.busy}
        closeOnBackdrop={false}
        title="What did you find?"
        description={
          deciding ? `${deciding.learner} · ${deciding.assignment}` : undefined
        }
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setDeciding(null)}
              disabled={action.busy}
              className="rounded border border-line-strong px-3 py-1.5 text-sm"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={action.busy || (noteRequired && !note.trim())}
              onClick={decide}
              className={clsx(
                "rounded-lg px-3 py-2 text-sm text-white disabled:opacity-40",
                noteRequired ? "bg-bad" : "bg-accent",
              )}
            >
              {action.busy ? "Saving" : chosen?.label}
            </button>
          </div>
        }
      >
        <div className="space-y-4">
          {deciding && (
            <div className="text-sm [overflow-wrap:anywhere]">
              <p>{deciding.summary}</p>
              <Signals flag={deciding} />
            </div>
          )}
          <FormErrors error={action.error} />
          <div className="space-y-2">
            {VERDICTS.map((item) => (
              <label
                key={item.state}
                className={clsx(
                  "flex cursor-pointer gap-3 rounded border p-3 text-sm",
                  verdict === item.state
                    ? "border-accent"
                    : "border-line hover:border-accent/50",
                )}
              >
                <input
                  type="radio"
                  name="verdict"
                  className="mt-1"
                  checked={verdict === item.state}
                  onChange={() => setVerdict(item.state)}
                />
                <span>
                  <span className="block font-medium">{item.label}</span>
                  <span className="block text-xs text-ink-muted">
                    {item.meaning}
                  </span>
                </span>
              </label>
            ))}
          </div>

          <label className="block space-y-1 text-sm">
            <span className="text-ink">
              What you looked at{noteRequired ? "" : " (optional)"}
            </span>
            <textarea
              value={note}
              onChange={(event) => setNote(event.target.value)}
              rows={3}
              placeholder="Which evidence supports your decision?"
              className="w-full rounded border border-line bg-transparent p-2 text-sm"
            />
            {noteRequired ? (
              <span className="block text-xs text-ink-muted">
                Explain which evidence supports the flag and what the reviewer
                should check.
              </span>
            ) : null}
          </label>
        </div>
      </Dialog>
    </div>
  );
}
