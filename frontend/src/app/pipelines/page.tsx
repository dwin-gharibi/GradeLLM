"use client";
import { ExtensionHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
} from "@/components/panels/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { ErrorNote, Loading } from "@/components/primitives";
import {
  fetcher,
  type JudgeDescription,
  type Me,
  type Paginated,
} from "@/lib/api";
import {
  publish,
  starter,
  validate,
  type Grader,
  type Pipeline,
  type Stage,
  type Version,
} from "@/lib/pipelines";
import { Flow, type Selection } from "./flow";
import { CompareButton } from "./comparison";
import { Runner } from "./runner";

export default function Pipelines() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  const selected = useSearchParams().get("version");
  const initial = useSWR<Version>(
    can("rubric.read") && selected
      ? `/pipelines/${encodeURIComponent(selected)}/`
      : null,
    fetcher,
  );
  const library = useSWR<Paginated<Version>>(
    can("rubric.read") ? "/pipelines/" : null,
    fetcher,
  );
  const catalogue = useSWR<{ judges: JudgeDescription[] }>(
    can("rubric.read") ? "/judges/" : null,
    fetcher,
  );
  const error = me.error || initial.error || library.error || catalogue.error;
  if (error) return <ErrorNote error={error} />;
  if (me.data && !can("rubric.read"))
    return (
      <p>Ask a workspace administrator for rubric access to view pipelines.</p>
    );
  if (!library.data || !catalogue.data || (selected && !initial.data))
    return <Loading />;
  return (
    <Editor
      key={`${me.data?.active_tenant}-${selected}`}
      initial={initial.data}
      first={library.data}
      judges={catalogue.data.judges}
      editable={can("rubric.write")}
      canCompare={can("analytics.read") && can("run.read")}
      canRun={can("run.execute") && can("run.read") && can("submission.read")}
    />
  );
}

function Editor({
  initial,
  first,
  judges,
  editable,
  canRun,
  canCompare,
}: {
  initial?: Version;
  first: Paginated<Version>;
  judges: JudgeDescription[];
  editable: boolean;
  canRun: boolean;
  canCompare: boolean;
}) {
  const { mutate } = useSWRConfig();
  const [page, setPage] = useState(1);
  const older = useSWR<Paginated<Version>>(
    page > 1 ? `/pipelines/?page=${page}` : null,
    fetcher,
  );
  const library = page === 1 ? first : older.data;
  const [version, setVersion] = useState<Version | undefined>(
    initial ?? first.results[0],
  );
  const [draft, setDraft] = useState<Pipeline>(() => version ?? starter());
  const [position, setPosition] = useState<Selection>([0, 0]);
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState<{ target?: Version } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const inspector = useRef<HTMLElement>(null);
  const flow = useRef<HTMLDivElement>(null);
  const [i, j] = position;
  const stage = draft.stages[i];
  const branch = stage.branches[j];
  const graders = draft.stages.flatMap((item) => item.branches);
  const total = graders.reduce((sum, item) => sum + item.points, 0);
  const currentGrader = draft.stages
    .slice(0, i)
    .reduce((sum, item) => sum + item.branches.length, j);
  function goToGrader(index: number) {
    for (const [stageIndex, item] of draft.stages.entries()) {
      if (index < item.branches.length) {
        setPosition([stageIndex, index]);
        inspector.current?.focus();
        return;
      }
      index -= item.branches.length;
    }
  }
  const problem = validate(draft, judges);
  const stale =
    version &&
    (!version.is_latest ||
      first.results.some(
        (row) => row.slug === version.slug && row.version > version.version,
      ));

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function open(target?: Version) {
    setVersion(target);
    setDraft(target ?? starter());
    setPosition([0, 0]);
    setDirty(false);
    setPending(null);
    setError(null);
  }
  function choose(target?: Version) {
    if (dirty) setPending({ target });
    else open(target);
  }
  function update(patch: Partial<Pipeline>) {
    setDraft({ ...draft, ...patch });
    setError(null);
    setDirty(true);
  }
  function updateStage(patch: Partial<Stage>) {
    update({
      stages: draft.stages.map((row, index) =>
        index === i ? { ...stage, ...patch } : row,
      ),
    });
  }
  function updateBranch(patch: Partial<Grader>) {
    updateStage({
      branches: stage.branches.map((row, index) =>
        index === j ? { ...branch, ...patch } : row,
      ),
    });
  }
  async function save() {
    setSaving(true);
    setError(null);
    try {
      const saved = await publish(draft, version);
      setVersion(saved);
      setDraft(saved);
      setDirty(false);
      setPage(1);
      void mutate(
        (key) =>
          (typeof key === "string" &&
            (key.startsWith("/pipelines/") || key.startsWith("/rubrics/"))) ||
          (Array.isArray(key) && key[0] === "rubric-library"),
      );
    } catch (exc) {
      setError(exc);
      void mutate("/pipelines/");
    } finally {
      setSaving(false);
    }
  }
  if (!version && !editable)
    return (
      <ExtensionHeader scene="pipeline" title="Grading pipelines">
        This workspace has no saved pipelines yet.
      </ExtensionHeader>
    );
  const writable = editable && !stale;
  const versions = library?.results ?? [];
  return (
    <div className="space-y-5 text-[13px]">
      <ExtensionHeader
        scene="pipeline"
        title="Grading pipelines"
        actions={
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            {first.count > 0 && (
              <SelectInput
                aria-label="Saved pipelines"
                className="min-w-0 max-w-64 flex-1 sm:min-w-44"
                disabled={saving}
                value={version?.id ?? ""}
                onChange={(e) =>
                  choose(versions.find((v) => v.id === e.target.value))
                }
              >
                {!version && (
                  <option value="" disabled>
                    Choose version
                  </option>
                )}
                {version && !versions.some((row) => row.id === version.id) && (
                  <option value={version.id}>
                    {version.title} · v{version.version}
                  </option>
                )}
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.title} · v{v.version}
                  </option>
                ))}
              </SelectInput>
            )}
            {page > 1 && (
              <Button onClick={() => setPage(page - 1)}>Newer</Button>
            )}
            {library?.next && (
              <Button onClick={() => setPage(page + 1)}>Older</Button>
            )}
            {editable && (
              <Button disabled={saving} onClick={() => choose()}>
                <Icon name="plus" size={15} />
                New pipeline
              </Button>
            )}
            {editable && version && (
              <Button
                disabled={saving || dirty}
                onClick={() => {
                  setVersion(undefined);
                  update({ title: (draft.title + " copy").slice(0, 150) });
                }}
              >
                <Icon name="copy" size={15} /> Duplicate
              </Button>
            )}
          </div>
        }
      >
        Graders in the same stage run together. The next stage can use their
        scores.
      </ExtensionHeader>
      <fieldset
        disabled={saving}
        className="panel flex min-w-0 flex-wrap items-center gap-3 p-4"
      >
        <TextInput
          aria-label="Pipeline name"
          readOnly={!writable}
          maxLength={150}
          value={draft.title}
          className="min-w-40 flex-1 font-medium"
          onChange={(e) => update({ title: e.target.value })}
        />
        <span role="status" className="text-xs text-ink-muted">
          {version ? `Version ${version.version}` : "Draft"}
          {dirty ? " · Unsaved" : version ? " · Saved" : ""}
        </span>
        {editable && dirty && (
          <Button onClick={() => choose(version)}>
            <Icon name="undo" size={14} /> Reset draft
          </Button>
        )}
        {canCompare && version && version.version > 1 && !dirty && (
          <CompareButton key={version.id} version={version} />
        )}
        {writable && (
          <Button
            tone="primary"
            disabled={saving || Boolean(problem) || (!dirty && !!version)}
            onClick={save}
          >
            <Icon name="save" size={15} />
            {saving
              ? "Saving…"
              : version
                ? "Save new version"
                : "Save pipeline"}
          </Button>
        )}
      </fieldset>
      <details className="panel group px-4 py-3">
        <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 text-[13px] font-medium [&::-webkit-details-marker]:hidden">
          <Icon name="sliders" size={16} className="text-accent" /> Grading
          policy
          <span className="font-normal text-ink-muted">
            {draft.judge_mode} · {Math.round(draft.pass_threshold * 100)}% to
            pass · review below{" "}
            {Math.round(draft.review_confidence_threshold * 100)}% confidence
          </span>
          <Icon
            name="chevron-down"
            className="ms-auto transition-transform group-open:rotate-180"
            size={15}
          />
        </summary>
        <fieldset
          disabled={!writable || saving}
          className="mt-4 grid items-start gap-4 md:grid-cols-3"
        >
          <Field label="Judge mode">
            {(props) => (
              <SelectInput
                {...props}
                value={draft.judge_mode}
                onChange={(event) => update({ judge_mode: event.target.value })}
              >
                {[
                  "balanced",
                  "strict",
                  "educational",
                  "industry",
                  "exam",
                  "recruiter",
                ].map((mode) => (
                  <option value={mode} key={mode}>
                    {mode}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          {(["pass_threshold", "review_confidence_threshold"] as const).map(
            (field) => (
              <Field
                key={field}
                label={
                  field === "pass_threshold"
                    ? "Passing score"
                    : "Review below confidence"
                }
              >
                {(props) => (
                  <div className="flex items-center gap-2">
                    <input
                      className="min-h-8 min-w-0 flex-1 accent-[rgb(var(--accent))]"
                      type="range"
                      {...props}
                      min={0}
                      max={100}
                      value={Math.round(draft[field] * 100)}
                      aria-valuetext={Math.round(draft[field] * 100) + "%"}
                      onChange={(e) =>
                        update({ [field]: Number(e.target.value) / 100 })
                      }
                    />
                    <span className="font-mono text-xs">
                      {Math.round(draft[field] * 100)}%
                    </span>
                  </div>
                )}
              </Field>
            ),
          )}
        </fieldset>
      </details>
      {problem && (
        <p role="alert" className="rounded-md bg-warn-soft p-3 text-warn">
          {problem}
        </p>
      )}
      {stale && (
        <p className="text-ink-muted">
          This version is read-only. Open the latest version to make changes.
        </p>
      )}
      <FormErrors error={error || older.error} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold tracking-tight">
          <Icon name="pipelines" className="text-accent" /> Grading flow
        </h2>
        <p className="text-xs tabular-nums text-ink-muted">
          {draft.stages.length} stages · {graders.length} graders · Pass at{" "}
          {Number((total * draft.pass_threshold).toFixed(2))} / {total}
        </p>
      </div>
      <div className="grid items-start gap-4 md:grid-cols-[minmax(0,1fr)_18rem] xl:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="min-w-0" ref={flow}>
          <Flow
            stages={draft.stages}
            position={position}
            editable={Boolean(writable && !saving)}
            change={(stages) => update({ stages })}
            select={(target, inspect) => {
              setPosition(target);
              if (inspect) inspector.current?.focus();
            }}
          />
        </div>
        <aside className="min-w-0 space-y-4 md:sticky md:top-4">
          <section
            ref={inspector}
            tabIndex={-1}
            id="grader-settings"
            aria-label="Grader settings"
            className="panel scroll-mt-16 p-4"
          >
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-1.5 text-sm font-semibold">
                <Icon name="sliders" size={15} /> Grader settings
              </h2>
              <span className="rounded bg-accent-soft px-2 py-1 text-xs font-medium text-accent">
                Stage {i + 1} · Grader {j + 1}
              </span>
            </div>
            {graders.length > 1 && (
              <div className="mb-4 flex items-center justify-between gap-1 border-y border-line py-2 text-xs">
                <button
                  type="button"
                  aria-label="Previous grader"
                  disabled={currentGrader === 0 || saving}
                  className="rounded p-2 text-ink-muted hover:bg-surface-muted disabled:opacity-30"
                  onClick={() => goToGrader(currentGrader - 1)}
                >
                  <Icon name="chevron-right" className="rotate-180" size={15} />
                </button>
                <span className="text-ink-muted tabular-nums">
                  Grader {currentGrader + 1} of {graders.length}
                </span>
                <button
                  type="button"
                  aria-label="Next grader"
                  disabled={currentGrader === graders.length - 1 || saving}
                  className="rounded p-2 text-ink-muted hover:bg-surface-muted disabled:opacity-30"
                  onClick={() => goToGrader(currentGrader + 1)}
                >
                  <Icon name="chevron-right" size={15} />
                </button>
              </div>
            )}
            <fieldset
              disabled={!writable || saving}
              className="min-w-0 space-y-3"
            >
              <Field label="Stage name">
                {(props) => (
                  <TextInput
                    {...props}
                    maxLength={100}
                    value={stage.title}
                    onChange={(e) => updateStage({ title: e.target.value })}
                  />
                )}
              </Field>
              <div className="grid grid-cols-[minmax(0,1fr)_5rem] gap-2">
                <Field label="Grader name">
                  {(props) => (
                    <TextInput
                      {...props}
                      maxLength={100}
                      value={branch.title}
                      onChange={(e) => updateBranch({ title: e.target.value })}
                    />
                  )}
                </Field>
                <Field label="Points">
                  {(props) => (
                    <TextInput
                      {...props}
                      type="number"
                      min={1}
                      max={1000}
                      step={1}
                      value={branch.points || ""}
                      onChange={(e) =>
                        updateBranch({ points: Number(e.target.value) })
                      }
                    />
                  )}
                </Field>
              </div>
              <Field
                label="Judge"
                hint={
                  branch.judge === "heuristic"
                    ? "The heuristic judge uses measured results. Choose a language model to follow custom instructions."
                    : judges.find((judge) => judge.name === branch.judge)?.model
                }
              >
                {(props) => (
                  <SelectInput
                    {...props}
                    value={branch.judge}
                    onChange={(e) => updateBranch({ judge: e.target.value })}
                  >
                    {!judges.some((judge) => judge.name === branch.judge) && (
                      <option value={branch.judge} disabled>
                        {branch.judge} · Unavailable
                      </option>
                    )}
                    {judges.map((judge) => (
                      <option
                        key={judge.name}
                        value={judge.name}
                        disabled={!judge.available}
                      >
                        {judge.name}
                        {judge.available
                          ? judge.native_media
                            ? " · Multimedia"
                            : ""
                          : " · Unavailable"}
                      </option>
                    ))}
                  </SelectInput>
                )}
              </Field>
              {writable &&
                draft.stages.some((stage) =>
                  stage.branches.some((row) => row.judge !== branch.judge),
                ) && (
                  <button
                    type="button"
                    className="min-h-7 text-xs font-medium text-accent hover:underline"
                    onClick={() =>
                      update({
                        stages: draft.stages.map((stage) => ({
                          ...stage,
                          branches: stage.branches.map((row) => ({
                            ...row,
                            judge: branch.judge,
                          })),
                        })),
                      })
                    }
                  >
                    Use {branch.judge} for all graders
                  </button>
                )}
              <Field label="Grading instructions">
                {(props) => (
                  <TextArea
                    {...props}
                    maxLength={4000}
                    rows={4}
                    placeholder="What should this grader check?"
                    value={branch.criterion}
                    onChange={(e) =>
                      updateBranch({ criterion: e.target.value })
                    }
                  />
                )}
              </Field>
              {writable && stage.branches.length < 4 && (
                <Button
                  className="me-2"
                  onClick={() => {
                    updateStage({
                      branches: [
                        ...stage.branches,
                        {
                          ...branch,
                          title: (branch.title + " copy").slice(0, 100),
                        },
                      ],
                    });
                    setPosition([i, stage.branches.length]);
                  }}
                >
                  <Icon name="copy" size={14} /> Duplicate grader
                </Button>
              )}
              {writable && stage.branches.length > 1 && (
                <button
                  className="min-h-7 text-xs font-medium text-bad hover:underline"
                  type="button"
                  onClick={() => {
                    updateStage({
                      branches: stage.branches.filter(
                        (_, index) => index !== j,
                      ),
                    });
                    setPosition([i, 0]);
                  }}
                >
                  Remove grader
                </button>
              )}
            </fieldset>
            <Button
              className="mt-3 w-full md:hidden"
              onClick={() =>
                flow.current
                  ?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')
                  ?.focus()
              }
            >
              Back to flow
            </Button>
          </section>
          {canRun && (
            <Runner
              key={version?.id ?? "draft"}
              version={version}
              blocked={Boolean(dirty || saving || problem)}
            />
          )}
        </aside>
      </div>
      <ConfirmDialog
        open={pending !== null}
        onClose={() => setPending(null)}
        onConfirm={() => open(pending?.target)}
        title="Discard unsaved changes?"
        description="Switching pipelines will discard your unsaved changes."
        confirmLabel="Discard changes"
        tone="danger"
      />
    </div>
  );
}
