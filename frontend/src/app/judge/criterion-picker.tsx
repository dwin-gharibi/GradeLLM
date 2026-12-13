"use client";

import { BookOpen, Check, Search } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";

import { Pager, useSearchTerm } from "@/components/cohort-controls";
import {
  Button,
  Field,
  SelectInput,
  TextInput,
} from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { fetcher, type JudgeAsk, type Paginated } from "@/lib/api";
import type { CriterionRow, RubricRow } from "@/lib/panels";
import { levelText } from "@/lib/rubric-builder";

export type CriterionCopy = Required<
  Pick<
    JudgeAsk,
    "criterion" | "title" | "key" | "max_score" | "guidance" | "anchors"
  >
> & { source: string };

function snapshot(rubric: RubricRow, row: CriterionRow): CriterionCopy {
  return {
    source: `${rubric.title} · v${rubric.version}`,
    title: row.title,
    key: row.key,
    criterion: row.description.trim() || row.title,
    max_score: row.weight,
    guidance: row.judge_prompt,
    anchors: (row.score_anchors ?? []).map((level) => ({
      score: level.score,
      rationale: levelText(level),
    })),
  };
}

function scaleIssue(copy: CriterionCopy) {
  if (!Number.isFinite(copy.max_score) || copy.max_score < 0.01)
    return "Choose a criterion worth at least 0.01 points.";
  if (
    copy.anchors.some(
      ({ score, rationale }) =>
        !Number.isFinite(score) ||
        score < 0 ||
        score > copy.max_score ||
        typeof rationale !== "string" ||
        !rationale.trim(),
    )
  )
    return "Each score anchor needs a description and a score within the point scale. Check this rubric or choose another criterion.";
  return "";
}

function Anchors({ copy }: { copy: CriterionCopy }) {
  return (
    <dl className="divide-y divide-line text-[13px]">
      {copy.anchors.map(({ score, rationale }, index) => (
        <div className="flex items-baseline gap-3 py-2" key={index}>
          <dt className="shrink-0 font-semibold tabular-nums">
            {score}/{copy.max_score}
          </dt>
          <dd className="min-w-0 whitespace-pre-wrap text-ink-muted">
            {rationale}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function AppliedCriterion({
  copy,
  onClear,
}: {
  copy: CriterionCopy;
  onClear: () => void;
}) {
  return (
    <div className="space-y-1 border-s-2 border-accent ps-3 text-[13px] leading-5">
      <div className="flex flex-wrap items-center justify-between gap-x-3">
        <span className="min-w-0 font-medium" role="status">
          {copy.source} · {copy.title} · {copy.max_score} points
        </span>
        <button
          type="button"
          className="min-h-8 font-medium text-accent hover:underline"
          onClick={onClear}
        >
          Clear criterion
        </button>
      </div>
      {copy.anchors.length > 0 && (
        <details>
          <summary className="font-medium text-accent">
            Score anchors ({copy.anchors.length})
          </summary>
          <Anchors copy={copy} />
        </details>
      )}
      <p className="text-xs leading-5 text-ink-muted">
        Editing the criterion or points removes the rubric reference, anchors
        and unchanged copied guidance.
      </p>
    </div>
  );
}

export function CriterionPicker({
  onClose,
  onApply,
}: {
  onClose: () => void;
  onApply: (value: CriterionCopy) => void;
}) {
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [rubricId, setRubricId] = useState("");
  const [criterionId, setCriterionId] = useState("");
  const term = useSearchTerm(query);
  const pending = term !== query.trim();
  const library = useSWR<Paginated<RubricRow>>(
    pending
      ? null
      : `/rubrics/?page_size=12&page=${page}&search=${encodeURIComponent(term)}`,
    fetcher,
    { revalidateOnFocus: false },
  );
  const data = library.data;
  const rubric =
    data?.count === 1
      ? data.results[0]
      : data?.results.find((item) => item.id === rubricId);
  const rows = rubric?.criteria ?? [];
  const row =
    rows.length === 1 ? rows[0] : rows.find((item) => item.id === criterionId);
  const copy = rubric && row ? snapshot(rubric, row) : null;
  const invalid = copy && scaleIssue(copy);
  const ready =
    copy && !invalid && !pending && !library.error && !library.isValidating;
  function showPage(next: number) {
    setPage(next);
    setRubricId("");
    setCriterionId("");
  }

  return (
    <Dialog
      open
      title="Use rubric criterion"
      description="Apply one saved criterion to this answer. The rubric stays unchanged. Checks, tests and evidence weights only run during full grading."
      onClose={onClose}
      footer={
        <>
          <Button tone="quiet" onClick={onClose}>
            Cancel
          </Button>
          <Button
            tone="primary"
            disabled={!ready}
            onClick={() => copy && ready && onApply(copy)}
          >
            <Check size={16} aria-hidden /> Apply criterion
          </Button>
        </>
      }
    >
      <div className="min-w-0 space-y-4 [overflow-wrap:anywhere]">
        <Field label="Find a rubric">
          {(props) => (
            <div className="relative">
              <Search
                size={15}
                aria-hidden
                className="pointer-events-none absolute start-3 top-3 text-ink-muted"
              />
              <TextInput
                {...props}
                className="ps-9"
                placeholder="Search by rubric title or slug"
                type="search"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  showPage(1);
                }}
              />
            </div>
          )}
        </Field>
        {library.error ? (
          <ErrorNote
            error={library.error}
            onRetry={() => void library.mutate()}
          />
        ) : pending || !data ? (
          <Loading label="Finding rubrics" />
        ) : !data.results.length ? (
          <p role="status" className="text-sm text-ink-muted">
            {term
              ? "No rubrics match. Try a shorter title or a different slug."
              : "No saved rubrics yet. You can enter a criterion directly."}
          </p>
        ) : (
          <>
            <div>
              <Field label="Rubric version">
                {(props) => (
                  <SelectInput
                    {...props}
                    value={rubric?.id ?? ""}
                    onChange={(event) => {
                      setRubricId(event.target.value);
                      setCriterionId("");
                    }}
                  >
                    {data.count > 1 && (
                      <option value="">Choose a version</option>
                    )}
                    {data.results.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.title} · v{item.version} · {item.slug}
                      </option>
                    ))}
                  </SelectInput>
                )}
              </Field>
              <Pager
                data={data}
                page={page}
                onChange={showPage}
                label="Rubric pages"
              />
            </div>
            {rubric &&
              (rows.length ? (
                <Field label="Scoring criterion">
                  {(props) => (
                    <SelectInput
                      {...props}
                      value={row?.id ?? ""}
                      onChange={(event) => setCriterionId(event.target.value)}
                    >
                      {rows.length > 1 && (
                        <option value="">Choose a criterion</option>
                      )}
                      {rows.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.title} · {item.weight} points · {item.key}
                        </option>
                      ))}
                    </SelectInput>
                  )}
                </Field>
              ) : (
                <p role="status" className="text-sm text-ink-muted">
                  This version has no criteria. Choose another version.
                </p>
              ))}
          </>
        )}
        {copy && (
          <section
            aria-label="Criterion preview"
            className="space-y-2 border-t border-line pt-3 text-[13px] leading-5"
          >
            <h3 className="flex items-center gap-2 font-semibold">
              <BookOpen
                size={16}
                aria-hidden
                className="shrink-0 text-accent"
              />
              {copy.title} · {copy.max_score} points
            </h3>
            <p className="whitespace-pre-wrap">{copy.criterion}</p>
            {copy.guidance && (
              <div>
                <h4 className="font-medium">Guidance</h4>
                <p className="whitespace-pre-wrap text-ink-muted">
                  {copy.guidance}
                </p>
              </div>
            )}
            {invalid ? (
              <p role="alert" className="text-warn">
                {invalid}
              </p>
            ) : (
              copy.anchors.length > 0 && (
                <div>
                  <h4 className="font-medium">Score anchors</h4>
                  <Anchors copy={copy} />
                </div>
              )
            )}
            <p className="text-xs leading-5 text-ink-muted">
              Applying replaces the criterion, points and guidance. Your answer,
              files and judge selection stay in place.
            </p>
          </section>
        )}
      </div>
    </Dialog>
  );
}
