"use client";

import { useEffect, useId, useRef, useState } from "react";
import clsx from "clsx";
import Link from "next/link";
import { Columns3, FilePenLine, LockKeyhole } from "lucide-react";
import { seriesColor, StackedBar } from "@/components/charts";
import { Icon } from "@/components/icon";
import { request } from "@/lib/api";
import {
  allocated,
  checkTypes,
  defaultBands,
  draftIssues,
  evidenceShares,
  gradeBands,
  levelText,
  localId,
  newCriterion,
  round,
  rubricPayload,
  slugify,
  splitPoints,
  uniqueKey,
  type Criterion,
  type Rubric,
} from "@/lib/rubric-builder";
import { Button, FormErrors, useWrite } from "./form";
import { CriterionEditor, EvidenceBar } from "./rubric-criterion";
import {
  Disclosure,
  ScoringSettings,
  StringField,
  Tool,
  ValueField,
} from "./rubric-fields";

function RubricPreview({ draft }: { draft: Rubric }) {
  const bands = draft.grade_bands.length ? gradeBands(draft) : defaultBands;
  return (
    <div className="divide-y divide-line border-t border-line">
      <section className="space-y-4 px-4 py-5 text-sm sm:px-6">
        {draft.description && (
          <p className="whitespace-pre-wrap">{draft.description}</p>
        )}
        <h3 className="text-base font-semibold tracking-tight">Grade scale</h3>
        <div className="flex flex-wrap gap-2">
          {bands.map(([label, min], index) => (
            <div
              className="flex items-baseline gap-2 border-s-2 border-accent/40 ps-2 pe-3"
              key={index}
            >
              <strong className="font-medium">{label}</strong>
              <span className="text-xs tabular-nums text-ink-muted">
                {round(min * 100)}%
              </span>
            </div>
          ))}
        </div>
        <p className="text-xs leading-relaxed text-ink-muted">
          <span className="capitalize">{draft.judge_mode}</span> judging ·{" "}
          {draft.voting_strategy.replaceAll("_", " ")} voting. Review below{" "}
          {round(draft.review_confidence_threshold * 100)}% confidence or above{" "}
          {round(draft.review_disagreement_threshold * 100)}% disagreement.
        </p>
      </section>
      {draft.criteria.map((row, i) => (
        <section className="space-y-4 px-4 py-6 sm:px-6" key={row.id}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-2 text-base font-semibold tracking-tight">
              <span
                aria-hidden
                className="size-2.5 rounded-full"
                style={{ background: seriesColor(i) }}
              />
              {row.title || "Untitled criterion"}
            </h3>
            <span className="text-sm tabular-nums">
              {row.is_optional
                ? "Optional · "
                : row.is_critical && "Critical · "}
              {row.weight || 0} pts
            </span>
          </div>
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink-muted">
            {row.description}
          </p>
          {row.score_anchors.length > 0 && (
            <dl className="divide-y divide-line border-y border-line text-[13px]">
              {row.score_anchors.map((level, index) => (
                <div
                  className="grid grid-cols-[5rem_1fr] gap-2 py-2.5"
                  key={index}
                >
                  <dt className="font-medium tabular-nums">
                    {level.score} pts
                  </dt>
                  <dd className="whitespace-pre-wrap">{levelText(level)}</dd>
                </div>
              ))}
            </dl>
          )}
          <EvidenceBar row={row} />
          {row.applies_to_kinds.length > 0 && (
            <p className="text-xs text-ink-muted">
              Applies to {row.applies_to_kinds.join(", ").replaceAll("_", " ")}
            </p>
          )}
          {!!row.checks?.length && (
            <ul className="space-y-1 text-[13px] text-ink-muted">
              {row.checks.map((check) => (
                <li key={check.id} className="flex items-start gap-2">
                  <Icon name="review" size={15} className="mt-0.5 shrink-0" />
                  <span>
                    {checkTypes[check.check_type]} · {check.title || check.key}
                    {check.is_blocking && " · blocks on a reported violation"}
                    {check.check_type === "metric" &&
                      " · comparison saved for reference only"}
                    {check.check_type === "rule" &&
                      " · requires a worker to report the result"}
                  </span>
                </li>
              ))}
            </ul>
          )}
          {row.judge_prompt && (
            <details className="text-[13px]">
              <summary>Judge instructions</summary>
              <p className="disclosure-body whitespace-pre-wrap text-ink-muted">
                {row.judge_prompt}
              </p>
            </details>
          )}
        </section>
      ))}
    </div>
  );
}

interface Props {
  rubric: Rubric;
  onChanged: (next: Rubric) => void;
  onDirty?: (dirty: boolean) => void;
  onCancel?: () => void;
  editable?: boolean;
  latestVersion?: number;
  slugs?: string[];
}

export function RubricEditor({
  rubric,
  onChanged,
  onDirty,
  onCancel,
  editable = true,
  latestVersion,
  slugs = [],
}: Props) {
  const creating = !rubric.id;
  const editorId = useId();
  const focusAfterEdit = useRef<string | null>(null);
  const [draft, setDraft] = useState(rubric);
  const [preview, setPreview] = useState(false);
  const [dirty, setDirty] = useState(creating);
  const [manualSlug, setManualSlug] = useState(!!rubric.slug);
  const [expanded, setExpanded] = useState<string | null>(
    creating ? rubric.criteria[0]?.id : null,
  );
  const [removed, setRemoved] = useState<{
    row: Criterion;
    index: number;
  } | null>(null);
  const { run, error, saving, reset, savedAt } = useWrite();
  const rows = draft.criteria;
  const readOnly = preview || !editable;
  const next = (latestVersion ?? rubric.version) + 1;
  const frozen =
    !creating &&
    (rubric.has_runs || rubric.is_locked || rubric.version < next - 1);
  const total = allocated(rows);
  const remaining = round(draft.total_points - total);
  const issues = draftIssues(draft, slugs);
  const keys = rows.map((item) => item.key);

  useEffect(() => {
    if (!focusAfterEdit.current) return;
    document.getElementById(focusAfterEdit.current)?.focus();
    focusAfterEdit.current = null;
  }, [rows]);

  useEffect(() => {
    onDirty?.(dirty);
    if (!dirty) return;
    const confirmNavigation = (event: MouseEvent) => {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.altKey ||
        !(event.target instanceof Element)
      )
        return;
      const link = event.target.closest<HTMLAnchorElement>("a[href]");
      if (
        !link ||
        link.target ||
        link.download ||
        link.origin !== window.location.origin ||
        link.pathname === window.location.pathname
      )
        return;
      if (
        !window.confirm("Leave this page and discard unsaved rubric changes?")
      ) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    document.addEventListener("click", confirmNavigation, true);
    return () => {
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("click", confirmNavigation, true);
    };
  }, [dirty, onDirty]);

  const change = (fields: Partial<Rubric>) => {
    reset();
    setDirty(true);
    setDraft({ ...draft, ...fields });
  };

  const insert = (row: Criterion, index: number) => {
    const criteria = [...rows];
    criteria.splice(index, 0, row);
    focusAfterEdit.current = editorId + "-trigger-" + row.id;
    setExpanded(row.id);
    change({ criteria });
  };
  const move = (index: number, direction: number) => {
    const criteria = [...rows];
    const [row] = criteria.splice(index, 1);
    criteria.splice(index + direction, 0, row);
    change({ criteria });
  };
  const save = async (version: boolean) => {
    if (issues.length || saving) return;
    const path = creating
      ? "/rubrics/"
      : "/rubrics/" + rubric.id + (version ? "/versions/" : "/");
    const saved = await run(() =>
      request<Rubric>(path, {
        method: creating || version ? "POST" : "PATCH",
        body: JSON.stringify(rubricPayload(draft)),
      }),
    );
    if (saved) {
      setDirty(false);
      setDraft(saved);
      setRemoved(null);
      onChanged(saved);
    }
  };

  return (
    <div className="panel min-w-0 [overflow-wrap:anywhere]">
      <section className="space-y-4 px-4 py-5 sm:px-6 sm:py-6">
        <header className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs font-medium text-ink-muted">
              <span
                title={
                  rubric.fingerprint
                    ? "Fingerprint " + rubric.fingerprint
                    : undefined
                }
              >
                {creating ? "New rubric" : "Version " + rubric.version}
              </span>
              {rubric.is_default && (
                <span className="text-accent">Default</span>
              )}
            </div>
            <h2 className="text-[22px] font-semibold leading-tight tracking-tight sm:text-2xl">
              {draft.title || "Untitled rubric"}
            </h2>
          </div>
          {editable && (
            <div
              role="group"
              aria-label="Rubric view"
              className="inline-flex gap-1"
            >
              {["Edit", "Preview"].map((label, i) => (
                <button
                  key={label}
                  type="button"
                  aria-pressed={preview === !!i}
                  onClick={() => setPreview(!!i)}
                  className={clsx(
                    "flex items-center gap-1.5 rounded-lg px-3 py-2 text-[13px] font-medium",
                    preview === !!i
                      ? "bg-accent-soft text-accent"
                      : "text-ink-muted hover:text-ink",
                  )}
                >
                  <Icon name={i ? "eye" : "edit"} size={15} /> {label}
                </button>
              ))}
            </div>
          )}
        </header>
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span
              className={clsx(
                "font-medium tabular-nums",
                remaining ? "text-warn" : "text-ink",
              )}
            >
              <strong className="font-semibold">{total}</strong> /{" "}
              {draft.total_points || 0} pts
              {remaining > 0 && " · " + remaining + " unassigned"}
              {remaining < 0 && " · " + -remaining + " over"}
            </span>
            <span className="tabular-nums text-ink-muted">
              Pass at {round(draft.pass_threshold * draft.total_points) || 0}{" "}
              pts ({round(draft.pass_threshold * 100) || 0}%)
            </span>
          </div>
          {total > 0 && (
            <StackedBar
              height={9}
              showLabels={false}
              segments={[
                ...rows.map((row, i) => ({
                  key: row.id,
                  label: row.title,
                  value: row.is_optional ? 0 : Math.max(0, row.weight || 0),
                  color: seriesColor(i),
                })),
                ...(remaining > 0
                  ? [
                      {
                        key: "remaining",
                        label: "Unassigned",
                        value: remaining,
                        color: "rgb(var(--line))",
                      },
                    ]
                  : []),
              ]}
            />
          )}
          {rows.some((row) => row.is_optional) && (
            <p className="text-xs leading-relaxed text-ink-muted">
              The total shows required points. Optional criteria count when the
              grader finds evidence.
            </p>
          )}
        </div>
        {frozen && editable && (
          <p className="flex gap-2 text-[13px] leading-relaxed text-ink-muted">
            <LockKeyhole aria-hidden size={15} className="mt-0.5 shrink-0" />
            This version is protected. Edits will be saved as v{next} and
            previous grades will stay unchanged.
          </p>
        )}
        {editable && !creating && rubric.has_rubric_tests && (
          <p className="rounded-lg bg-warn-soft px-3 py-2.5 text-[13px] leading-relaxed text-warn">
            <strong>Tests are linked to v{rubric.version}.</strong> Saving as v
            {next} leaves those links on v{rubric.version}. Assignment tests
            still apply. Before grading, review the{" "}
            <Link
              href="/settings/tests"
              className="font-medium underline underline-offset-2"
            >
              test suites and criterion keys
            </Link>
            .
          </p>
        )}
      </section>

      {readOnly ? (
        <RubricPreview draft={draft} />
      ) : (
        <fieldset disabled={saving} className="min-w-0">
          <section className="px-4 sm:px-6">
            <Disclosure
              title="Rubric details"
              icon={FilePenLine}
              initiallyOpen={creating}
              note="Name, points & pass mark"
            >
              <div className="grid gap-4 sm:grid-cols-2">
                <StringField
                  label="Rubric name"
                  value={draft.title}
                  maxLength={255}
                  placeholder="e.g. Final project"
                  onChange={(title) =>
                    change({
                      title,
                      ...(!manualSlug && { slug: slugify(title) }),
                    })
                  }
                />
                {creating && (
                  <StringField
                    label="Slug"
                    value={draft.slug}
                    maxLength={128}
                    placeholder="final-project"
                    onChange={(slug) => {
                      setManualSlug(true);
                      change({ slug });
                    }}
                  />
                )}
                <div className="grid grid-cols-2 gap-3">
                  <ValueField
                    label="Total points"
                    value={draft.total_points}
                    onChange={(total_points) => change({ total_points })}
                  />
                  <ValueField
                    label="Pass mark (%)"
                    percent
                    max={100}
                    value={draft.pass_threshold}
                    onChange={(pass_threshold) => change({ pass_threshold })}
                  />
                </div>
                <div className={creating ? "" : "sm:col-span-2"}>
                  <StringField
                    label="Description"
                    value={draft.description}
                    rows={2}
                    placeholder="What should students demonstrate?"
                    onChange={(description) => change({ description })}
                  />
                </div>
              </div>
            </Disclosure>
            <ScoringSettings draft={draft} change={change} />
          </section>
          <section className="border-t border-line">
            <header className="flex flex-wrap items-center justify-between gap-3 px-4 py-4 sm:px-6">
              <h3 className="me-auto text-lg font-semibold tracking-tight">
                Criteria{" "}
                <span className="ms-1 text-sm font-normal text-ink-muted">
                  {rows.length}
                </span>
              </h3>
              {rows.filter((row) => !row.is_optional).length > 1 && (
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 py-2 text-[13px] font-medium text-accent hover:underline disabled:text-ink-faint"
                  disabled={
                    draft.total_points <= 0 ||
                    !Number.isFinite(draft.total_points)
                  }
                  title="Distribute points evenly and rescale scoring levels"
                  onClick={() =>
                    change({ criteria: splitPoints(rows, draft.total_points) })
                  }
                >
                  <Columns3 size={15} aria-hidden /> Split points evenly
                </button>
              )}
              <Button
                id={editorId + "-add"}
                onClick={() =>
                  insert(
                    newCriterion(keys, remaining > 0 ? remaining : 10),
                    rows.length,
                  )
                }
              >
                <Icon name="plus" size={16} /> Add criterion
              </Button>
            </header>
            {removed && (
              <div
                className="flex items-center justify-between gap-2 bg-surface-sunken px-4 py-2 text-[13px]"
                role="status"
              >
                Removed {removed.row.title || "criterion"}
                <Button
                  onClick={() => {
                    insert(
                      { ...removed.row, key: uniqueKey(removed.row.key, keys) },
                      removed.index,
                    );
                    setRemoved(null);
                  }}
                >
                  <Icon name="undo" size={15} /> Undo
                </Button>
              </div>
            )}
            {rows.map((row, index) => {
              const name = row.title || "Criterion " + (index + 1);
              const open = expanded === row.id;
              const triggerId = editorId + "-trigger-" + row.id;
              const bodyId = editorId + "-body-" + row.id;
              const sources = evidenceShares(row);
              const levels = row.score_anchors.length;
              return (
                <div
                  key={row.id}
                  className={clsx(
                    "border-t border-line",
                    open && "bg-surface-muted/50",
                  )}
                >
                  <div className="px-4 sm:px-6">
                    <button
                      type="button"
                      id={triggerId}
                      aria-controls={bodyId}
                      aria-expanded={open}
                      onClick={() => setExpanded(open ? null : row.id)}
                      className="disclosure-trigger gap-3 py-3 text-sm aria-expanded:text-accent"
                    >
                      <span
                        aria-hidden
                        className="size-2.5 shrink-0 rounded-full"
                        style={{ background: seriesColor(index) }}
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block text-[15px] font-medium">
                          {name}
                        </span>
                        <span className="mt-1 block text-xs leading-relaxed text-ink-muted">
                          {row.is_optional
                            ? "Optional · "
                            : row.is_critical && "Critical · "}
                          {levels > 0 &&
                            levels +
                              (levels === 1 ? " level · " : " levels · ")}
                          {sources.length === 1
                            ? sources[0].label
                            : sources.length + " evidence sources"}
                        </span>
                      </span>
                      <span className="shrink-0 font-medium tabular-nums">
                        {row.weight || 0} pts
                      </span>
                    </button>
                  </div>
                  <div
                    id={bodyId}
                    className="disclosure-content"
                    hidden={!open}
                  >
                    {open && (
                      <div
                        role="group"
                        aria-label={"Actions for " + name}
                        className="mb-2 flex flex-wrap items-center justify-end px-4 sm:px-6"
                      >
                        <span className="me-auto text-xs text-ink-muted">
                          Criterion actions
                        </span>
                        <Tool
                          icon="up"
                          label={"Move " + name + " up"}
                          disabled={index === 0}
                          onClick={() => move(index, -1)}
                        />
                        <Tool
                          icon="down"
                          label={"Move " + name + " down"}
                          disabled={index === rows.length - 1}
                          onClick={() => move(index, 1)}
                        />
                        <Tool
                          icon="copy"
                          label={"Duplicate " + name}
                          onClick={() =>
                            insert(
                              {
                                ...row,
                                id: localId(),
                                key: uniqueKey(row.key + "-copy", keys),
                                title: (name + " copy").slice(0, 255),
                              },
                              index + 1,
                            )
                          }
                        />
                        <Tool
                          icon="trash"
                          label={"Remove " + name}
                          onClick={() => {
                            const neighbor = rows[index + 1] ?? rows[index - 1];
                            focusAfterEdit.current = neighbor
                              ? editorId + "-trigger-" + neighbor.id
                              : editorId + "-add";
                            setExpanded(null);
                            setRemoved({ row, index });
                            change({
                              criteria: rows.filter((_, i) => i !== index),
                            });
                          }}
                        />
                      </div>
                    )}
                    {open && (
                      <CriterionEditor
                        row={row}
                        change={(fields) =>
                          change({
                            criteria: rows.map((item, i) =>
                              i === index ? { ...item, ...fields } : item,
                            ),
                          })
                        }
                      />
                    )}
                  </div>
                </div>
              );
            })}
          </section>
        </fieldset>
      )}

      {editable && (
        <>
          <FormErrors error={error} />
          {issues.length > 0 && (
            <ul
              aria-label="Before saving"
              className="space-y-1 bg-warn-soft px-4 py-3 text-[13px] text-warn sm:px-6"
            >
              {issues.map((message, i) => (
                <li key={i}>{message}</li>
              ))}
            </ul>
          )}
          <div className="sticky bottom-0 z-10 flex flex-wrap items-center justify-between gap-3 rounded-b-[var(--radius)] border-t border-line bg-surface px-4 py-4 sm:px-6">
            <span className="text-xs text-ink-muted" role="status">
              {saving
                ? "Saving…"
                : issues.length
                  ? "Resolve the issues above to save"
                  : dirty
                    ? "Unsaved changes"
                    : savedAt
                      ? "Changes saved"
                      : "Up to date"}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {creating && onCancel && (
                <Button disabled={saving} onClick={onCancel}>
                  Cancel
                </Button>
              )}
              {!creating && dirty && (
                <Button
                  disabled={saving}
                  onClick={() => {
                    reset();
                    setDirty(false);
                    setDraft(rubric);
                    setRemoved(null);
                    setExpanded(null);
                  }}
                >
                  Discard edits
                </Button>
              )}
              {!creating && !frozen && (
                <Button
                  disabled={saving || issues.length > 0}
                  onClick={() => save(true)}
                >
                  Save as v{next}
                </Button>
              )}
              <Button
                tone="primary"
                disabled={saving || issues.length > 0 || (!frozen && !dirty)}
                onClick={() => save(!!frozen)}
              >
                <Icon name="save" size={16} />
                {creating
                  ? "Create rubric"
                  : frozen
                    ? "Save as v" + next
                    : "Save changes"}
              </Button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
