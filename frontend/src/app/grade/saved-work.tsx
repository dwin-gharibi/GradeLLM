"use client";

import Link from "next/link";
import {
  ArrowLeft,
  ExternalLink,
  FileText,
  FolderOpen,
  ListChecks,
} from "lucide-react";
import { useState } from "react";
import useSWR from "swr";

import { Pager, SearchBox, useSearchTerm } from "@/components/cohort-controls";
import { Button } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Paginated } from "@/lib/api";
import { formatBytes } from "@/lib/panels";
import { sourceTitle, type Collected } from "./collected";
import { actions, GradeSection, sheet } from "./section";

export function SavedWork({
  assignment,
  selected,
  onSelect,
  back,
  next,
}: {
  assignment: string;
  selected?: Collected;
  onSelect: (row?: Collected) => void;
  back: () => void;
  next: () => void;
}) {
  const [query, setQuery] = useState("");
  const [ungraded, setUngraded] = useState(false);
  const [page, setPage] = useState(1);
  const term = useSearchTerm(query);
  const filters = new URLSearchParams({
    assignment,
    page: String(page),
    page_size: "8",
    ordering: "-created_at,-id",
  });
  if (term) filters.set("search", term);
  if (ungraded) filters.set("latest_status", "ungraded");
  const { data, error, mutate } = useSWR<Paginated<Collected>>(
    selected ? null : `/submissions/?${filters}`,
    fetcher,
  );
  return (
    <div className={sheet}>
      <GradeSection
        icon={FolderOpen}
        title={selected ? "Selected submission" : "Choose a submission"}
        subtitle="Grading uses the original files and keeps the learner’s attempt number."
        action={
          selected && (
            <Button onClick={() => onSelect()}>Change submission</Button>
          )
        }
      >
        {selected ? (
          <div className="space-y-3">
            <div>
              <h3 className="font-semibold">
                {selected.learner?.display_name || "Anonymous"}
              </h3>
              <p className="mt-1 text-[13px] text-ink-muted">
                {sourceTitle(selected.source)} · Attempt {selected.attempt} ·{" "}
                {new Date(
                  selected.submitted_at || selected.created_at,
                ).toLocaleString()}
              </p>
              {selected.external_ref && (
                <p className="text-xs text-ink-muted">
                  Reference {selected.external_ref}
                </p>
              )}
            </div>
            <ul
              className="max-h-64 divide-y divide-line overflow-auto border-y border-line"
              aria-label="Saved files"
            >
              {selected.assets.map((file) => (
                <li
                  key={file.id}
                  className="flex items-center gap-2 py-2.5 text-[13px]"
                >
                  <FileText
                    size={16}
                    className="shrink-0 text-accent"
                    aria-hidden
                  />
                  <bdi>{file.path}</bdi>
                  <span className="ms-auto shrink-0 text-xs text-ink-muted">
                    {formatBytes(file.size_bytes)}
                  </span>
                </li>
              ))}
            </ul>
            <Link
              href={`/submissions?id=${selected.id}`}
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
              target="_blank"
              rel="noopener"
            >
              Review files and grading history{" "}
              <ExternalLink size={14} aria-hidden />
              <span className="sr-only"> (opens in a new tab)</span>
            </Link>
            {selected.latest_status && (
              <p className="text-sm text-ink-muted">
                Latest run · {selected.latest_status.replaceAll("_", " ")}.
                Grading again preserves all previous results.
              </p>
            )}
            {!selected.assets.length && (
              <p role="alert" className="text-sm text-warn">
                This submission has no files to grade. Choose another
                submission.
              </p>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3">
              <SearchBox
                label="Find saved work"
                hint="Learner, reference or file"
                value={query}
                onChange={(value) => {
                  setQuery(value);
                  setPage(1);
                }}
              />
              <label className="flex items-center gap-2 text-[13px]">
                <input
                  type="checkbox"
                  checked={ungraded}
                  onChange={(e) => {
                    setUngraded(e.target.checked);
                    setPage(1);
                  }}
                />
                Ungraded only
              </label>
            </div>
            {error ? (
              <ErrorNote error={error} onRetry={() => void mutate()} />
            ) : !data ? (
              <Loading label="Finding submissions" />
            ) : !data.results.length ? (
              <p className="py-3 text-sm text-ink-muted">
                {term || ungraded
                  ? "No submissions match. Try a different search or clear the ungraded filter."
                  : "This assignment has no submissions yet. Go back to Question to choose another assignment."}
              </p>
            ) : (
              <>
                <ul className="divide-y divide-line border-y border-line">
                  {data.results.map((row) => (
                    <li key={row.id}>
                      <button
                        type="button"
                        onClick={() => onSelect(row)}
                        className="flex w-full flex-wrap items-center justify-between gap-2 rounded px-2 py-3 text-start hover:bg-surface-muted"
                      >
                        <span className="min-w-0 flex-[1_1_12rem]">
                          <span className="block text-sm font-semibold">
                            {row.learner?.display_name || "Anonymous"} · Attempt{" "}
                            {row.attempt}
                          </span>
                          <span className="block text-xs leading-5 text-ink-muted">
                            {sourceTitle(row.source)} ·{" "}
                            {new Date(
                              row.submitted_at || row.created_at,
                            ).toLocaleString()}{" "}
                            ·{" "}
                            {row.latest_status?.replaceAll("_", " ") ||
                              "Ungraded"}
                          </span>
                          <span className="block truncate text-xs text-ink-muted">
                            {row.external_ref || row.assets[0]?.path}{" "}
                            {row.assets.length > 1 &&
                              ` · ${row.assets.length} files`}
                          </span>
                        </span>
                        <span className="text-[13px] font-medium text-accent">
                          Select
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                <Pager
                  data={data}
                  page={page}
                  onChange={setPage}
                  label="Saved work pages"
                />
              </>
            )}
          </div>
        )}
      </GradeSection>
      <div className={actions}>
        <Button onClick={back}>
          <ArrowLeft size={16} aria-hidden /> Back
        </Button>
        <Button
          tone="primary"
          onClick={next}
          disabled={!selected?.assets.length}
        >
          <ListChecks size={16} aria-hidden /> Choose judges and tests
        </Button>
      </div>
    </div>
  );
}
