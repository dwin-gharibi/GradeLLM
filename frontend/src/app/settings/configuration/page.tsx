"use client";

import clsx from "clsx";
import { ArrowLeft, Braces, CircleCheck, Info, Save } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR from "swr";

import { SceneHeader } from "@/components/extension-header";
import { Notice } from "@/components/notice";
import { Icon } from "@/components/icon";
import { ConfigField } from "@/components/panels/config-field";
import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { Dialog } from "@/components/ui/dialog";
import { useToast } from "@/components/ui/toast";
import {
  fetcher,
  type Capabilities,
  type GraderProfile,
  type Me,
} from "@/lib/api";
import {
  configuration,
  flatten,
  type ConfigReport,
  type ConfigSave,
  type ConfigurationSnapshot,
} from "@/lib/configuration";
import type { AssignmentRow } from "@/lib/panels";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";
import {
  sections,
  workspaceOnly,
  help,
  fieldSchema,
  fieldLabel,
  groupLabel,
  units,
} from "./catalogue";
import {
  draftValue,
  fieldProblem,
  matches,
  payloads,
  readable,
  updateDraft,
  type Draft,
} from "./draft";
import { FeatureSwitches } from "./feature-switches";
import { WorkspaceTools } from "./workspace-tools";

const KEY = "/configuration/config/";
const FLAGS = "/configuration/flags/";

export default function ConfigurationPage() {
  const me = useSWR<Me>("/me/", fetcher);
  if (me.error) return <ErrorNote error={me.error} />;
  if (!me.data) return <Loading />;
  const permissions = me.data.permissions ?? me.data.scopes ?? [];
  if (!permissions.includes("*") && !permissions.includes("tenant.manage")) {
    return (
      <SceneHeader scene="settings">
        <h1 className="text-2xl font-semibold tracking-tight">Configuration</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Only workspace managers can change these defaults.
        </p>
        <Link
          href="/settings"
          className="mt-3 inline-block text-sm font-medium text-accent"
        >
          Back to settings
        </Link>
      </SceneHeader>
    );
  }
  return <Editor />;
}

function Editor() {
  const [scope, setScope] = useState("");
  const [section, setSection] = useState("");
  const [query, setQuery] = useState("");
  const [detailed, setDetailed] = useState(false);
  const [onlyOverrides, setOnlyOverrides] = useState(false);
  const [draft, setDraft] = useState<Draft>({});
  const [reason, setReason] = useState("");
  const [report, setReport] = useState<ConfigReport | null>(null);
  const [review, setReview] = useState(false);
  const [checking, setChecking] = useState(false);
  const action = useAction<ConfigSave>();
  const toast = useToast();
  const busy = action.busy || checking;
  const edited = Object.keys(draft);
  const dirty = edited.length > 0;
  const snapshotKey = scope
    ? KEY + "?assignment=" + encodeURIComponent(scope)
    : KEY;
  const snapshot = useSWR<ConfigurationSnapshot>(snapshotKey, fetcher, {
    revalidateOnFocus: !dirty,
    revalidateOnReconnect: !dirty,
  });
  const assignments = useSettingsList<AssignmentRow>("/assignments/");
  const profiles = useSettingsList<GraderProfile>("/graders/?is_active=true");
  const capabilities = useSWR<Capabilities>("/capabilities/", fetcher);
  const flags = useSWR(FLAGS, () => configuration.flags());
  const data = snapshot.data;

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setSection(params.get("section") ?? "");
    setQuery(params.get("field") ?? "");
  }, []);

  useEffect(() => {
    if (!dirty) return;
    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  if (snapshot.error && !data) return <ErrorNote error={snapshot.error} />;
  if (!data) return <Loading />;

  const names = data.sections.filter(
    (name) => !scope || !workspaceOnly.has(name),
  );
  const active = names.includes(section) ? section : names[0];
  const organization = flatten(data.overrides ?? {});
  const overrides = scope
    ? flatten(data.assignment_overrides ?? {})
    : organization;
  const inherited = flatten(data.inherited ?? {});
  const resolved = flatten(data.resolved);
  const value = (path: string) => draftValue(draft, path, resolved, inherited);
  const overridePaths = Object.keys(overrides);
  const leads = profiles.data?.results.map((profile) => profile.slug);
  const searching = !!query.trim();
  const fields = Object.keys(resolved).filter((path) => {
    const name = path.split(".")[0];
    if (!names.includes(name)) return false;
    if (onlyOverrides && !Object.hasOwn(overrides, path)) return false;
    if (!searching) return onlyOverrides || name === active;
    return matches(
      query,
      path,
      fieldLabel(path),
      units[path],
      sections[name]?.title,
      data.fields?.[path]?.description,
      help[path],
    );
  });
  const switches = flags.data?.flags.filter((flag) =>
    matches(query, flag.key, flag.description, "feature flags"),
  );
  const matchingSwitches = scope || onlyOverrides ? 0 : (switches?.length ?? 0);
  const problems: Record<string, string> = {};
  for (const path of edited) {
    const error = fieldProblem(path, value(path), data.fields?.[path]);
    if (error) problems[path] = error;
  }
  const invalid = Object.keys(problems);
  for (const issue of report?.errors ?? [])
    problems[issue.path] = issue.message;
  const sectionInfo = sections[active];
  const unavailable = Object.entries(data.unavailable_modalities ?? {});
  const showEvidence =
    unavailable.length > 0 &&
    ["grading", "judges"].includes(active) &&
    !searching &&
    !onlyOverrides;
  const canAssign =
    flags.data?.enabled["governance.assignment-overrides"] !== false;

  function clearDraft() {
    setDraft({});
    setReason("");
    setReview(false);
    setReport(null);
  }

  function edit(path: string, change: Draft[string] | null) {
    const next = updateDraft(draft, path, change, resolved, overrides);
    if (Object.keys(next).length === 0) {
      clearDraft();
    } else {
      setDraft(next);
      setReport(null);
    }
  }

  function select(name: string) {
    setSection(name);
    setQuery("");
    setOnlyOverrides(false);
  }

  function jumpTo(path: string) {
    setReview(false);
    select(path.split(".")[0]);
    requestAnimationFrame(() => {
      const row = document.getElementById("setting-" + path);
      row?.scrollIntoView({ block: "center" });
      row
        ?.querySelector<HTMLElement>("input, select, textarea")
        ?.focus({ preventScroll: true });
    });
  }

  async function validate() {
    setChecking(true);
    try {
      const result = await configuration.validate(
        payloads(draft, overrides).complete,
        scope || undefined,
      );
      setReport(result);
      if (result.valid) {
        toast.success(
          result.warnings.length
            ? "Review the warnings before saving these changes."
            : "All checks passed.",
        );
      } else {
        toast.error("Review the highlighted settings.");
      }
    } catch (error) {
      toast.error("Could not check these changes", error);
    } finally {
      setChecking(false);
    }
  }

  async function save() {
    const { complete, patch, unset } = payloads(draft, overrides);
    await action.run(
      () =>
        scope
          ? configuration.assignment(scope, complete, reason.trim())
          : configuration.patch(patch, reason.trim(), unset),
      {
        success: scope
          ? "Saved assignment settings."
          : "Saved. A new version was recorded.",
        failure: "Could not save configuration",
        revalidate: [snapshotKey, FLAGS, "/me/", KEY + "history/"],
        onDone: (saved) => {
          clearDraft();
          if (saved.warnings?.length)
            setReport({ valid: true, errors: [], warnings: saved.warnings });
        },
        onError: (caught) => {
          const detail = (caught as { detail?: Partial<ConfigReport> })?.detail;
          if (Array.isArray(detail?.errors)) {
            setReport({
              valid: false,
              errors: detail.errors,
              warnings: detail.warnings ?? [],
            });
          }
        },
      },
    );
  }

  return (
    <div className="min-w-0 space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="settings">
        <Link
          href="/settings"
          className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
        >
          <ArrowLeft size={13} aria-hidden /> Settings
        </Link>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">
          Configuration
        </h1>
        <p className="mt-1 max-w-xl text-[13px] leading-relaxed text-ink-muted">
          {scope
            ? "Edits apply to this assignment. Remove an override to follow the workspace default."
            : "Set workspace defaults or choose an assignment to customize its grading."}
          {!scope && data.version !== null && (
            <span className="ms-2 font-medium">Version {data.version}</span>
          )}
        </p>
        {!scope && (
          <div className="mt-3">
            <WorkspaceTools disabled={dirty || busy} />
          </div>
        )}
      </SceneHeader>

      <div className="grid min-w-0 gap-4 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <label className="min-w-0 space-y-1.5">
          <span className="label block">Apply settings to</span>
          <SelectInput
            value={scope}
            disabled={dirty || busy || (!scope && !canAssign)}
            onChange={(event) => {
              setScope(event.target.value);
              select(workspaceOnly.has(active) ? "grading" : active);
              clearDraft();
            }}
          >
            <option value="">Workspace defaults</option>
            {assignments.data?.results.map((row) => (
              <option key={row.id} value={row.slug}>
                {row.title} · {row.slug}
              </option>
            ))}
          </SelectInput>
        </label>
        <label className="min-w-0 space-y-1.5">
          <span className="label block">Find a setting</span>
          <span className="relative block">
            <Icon
              name="search"
              size={16}
              className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
            />
            <TextInput
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search across sections"
              className="ps-9"
            />
          </span>
        </label>
      </div>
      {assignments.error && (
        <p className="text-sm text-bad">
          Could not load assignments. Workspace defaults are still available.
        </p>
      )}
      {!canAssign && (
        <p className="text-sm text-ink-muted">
          Enable assignment overrides in Feature flags to customize individual
          assignments.
        </p>
      )}
      <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <nav
          aria-label="Configuration sections"
          className="min-w-0 lg:sticky lg:top-5"
        >
          <div className="grid grid-cols-2 gap-1 sm:grid-cols-3 lg:grid-cols-1">
            {names.map((name) => {
              const selected = !searching && !onlyOverrides && active === name;
              const hasProblem = Object.keys(problems).some((path) =>
                path.startsWith(name + "."),
              );
              const count = edited.filter((path) =>
                path.startsWith(name + "."),
              ).length;
              return (
                <button
                  key={name}
                  type="button"
                  aria-label={sections[name]?.title ?? name}
                  aria-pressed={selected}
                  onClick={() => select(name)}
                  className={clsx(
                    "flex min-w-0 items-center gap-2 rounded-lg px-2.5 py-2.5 text-start text-[13px] font-medium transition-colors",
                    selected
                      ? "bg-accent-soft text-accent"
                      : "text-ink-muted hover:bg-surface-muted hover:text-ink",
                  )}
                >
                  <Icon
                    name={sections[name]?.icon ?? "settings"}
                    size={17}
                    className="shrink-0"
                  />
                  {sections[name]?.title ?? name}
                  {(count > 0 || hasProblem) && (
                    <span
                      className={clsx(
                        "ms-auto text-xs font-semibold",
                        hasProblem ? "text-bad" : "text-accent",
                      )}
                    >
                      {hasProblem ? "!" : count}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
          <div className="mt-2 grid grid-cols-2 gap-1 border-t border-line pt-2 lg:grid-cols-1">
            <button
              type="button"
              aria-pressed={onlyOverrides}
              onClick={() => setOnlyOverrides(!onlyOverrides)}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] font-medium text-ink-muted hover:bg-surface-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
            >
              <Icon name="sliders" size={17} />
              Overrides{" "}
              <span className="ms-auto tabular-nums">
                {overridePaths.length}
              </span>
            </button>
            <button
              type="button"
              aria-pressed={detailed}
              onClick={() => setDetailed(!detailed)}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-[13px] font-medium text-ink-muted hover:bg-surface-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
            >
              <Braces size={17} aria-hidden /> Show field IDs
              {detailed && (
                <CircleCheck className="ms-auto" size={15} aria-hidden />
              )}
            </button>
          </div>
        </nav>

        <div className="min-w-0 space-y-4">
          <section className="panel min-w-0">
            <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line p-4 sm:px-5">
              <div className="min-w-0">
                <h2 className="text-base font-semibold tracking-tight text-ink">
                  {searching
                    ? "Search results"
                    : onlyOverrides
                      ? "Saved overrides"
                      : (sectionInfo?.title ?? active)}
                </h2>
                <p className="mt-1 text-[13px] text-ink-muted">
                  {searching || onlyOverrides
                    ? [
                        fields.length +
                          (onlyOverrides
                            ? fields.length === 1
                              ? " override"
                              : " overrides"
                            : fields.length === 1
                              ? " setting"
                              : " settings"),
                        matchingSwitches > 0
                          ? matchingSwitches +
                            (matchingSwitches === 1
                              ? " feature flag"
                              : " feature flags")
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    : sectionInfo?.summary}
                </p>
              </div>
              {showEvidence && (
                <details className="basis-full text-[13px] text-ink-muted">
                  <summary className="w-fit">
                    <Info size={15} aria-hidden />
                    <span>
                      {unavailable.length} unavailable{" "}
                      {unavailable.length === 1
                        ? "evidence type"
                        : "evidence types"}
                    </span>
                  </summary>
                  <ul className="disclosure-body space-y-2 leading-relaxed">
                    {unavailable.map(([kind, why]) => (
                      <li
                        key={kind}
                        className="grid gap-x-4 gap-y-0.5 sm:grid-cols-[minmax(7rem,22%)_1fr]"
                      >
                        <strong className="font-medium capitalize text-ink">
                          {kind.replaceAll("_", " ")}
                        </strong>
                        <span>{why}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {(searching || onlyOverrides) && (
                <button
                  type="button"
                  onClick={() => select(active)}
                  className="text-[13px] font-medium text-accent hover:underline"
                >
                  Clear filters
                </button>
              )}
            </header>
            {!fields.length && matchingSwitches === 0 && (
              <p className="p-6 text-sm text-ink-muted">
                {onlyOverrides && !overridePaths.length
                  ? "All settings use their default values."
                  : "No settings match. Try a shorter search or clear the filters."}
              </p>
            )}
            <div className="divide-y divide-line">
              {fields.map((path, index) => {
                const parts = path.split(".");
                const parent = parts.slice(0, -1).join(".");
                const previous = fields[index - 1]
                  ?.split(".")
                  .slice(0, -1)
                  .join(".");
                const group =
                  parent !== previous &&
                  (parts.length > 2 || searching || onlyOverrides);
                return (
                  <div key={scope + path}>
                    {group && (
                      <h3 className="bg-surface-muted px-4 py-2 text-xs font-semibold capitalize text-ink-muted sm:px-5">
                        {groupLabel(parent)}
                      </h3>
                    )}
                    <ConfigField
                      schema={fieldSchema(
                        path,
                        data.fields?.[path],
                        capabilities.data,
                        leads,
                        value("agents.lead_profile"),
                      )}
                      path={path}
                      label={fieldLabel(path)}
                      unit={units[path]}
                      detailed={
                        detailed ||
                        query.trim().toLowerCase() === path ||
                        report?.valid === false
                      }
                      placeholder={
                        path.endsWith("_budget_usd") ||
                        path === "policy.resubmission.max_attempts"
                          ? "Unlimited"
                          : path.startsWith("retention.")
                            ? "Indefinitely"
                            : undefined
                      }
                      value={value(path)}
                      previous={readable(resolved[path])}
                      inherited={readable(inherited[path])}
                      source={data.sources[path] ?? "deployment"}
                      overridden={Object.hasOwn(overrides, path)}
                      dirty={!!draft[path]}
                      clearing={draft[path]?.kind === "inherit"}
                      error={problems[path]}
                      disabled={busy}
                      onChange={(next) =>
                        edit(path, { kind: "set", value: next })
                      }
                      onClear={() => edit(path, { kind: "inherit" })}
                      onUndo={() => edit(path, null)}
                    />
                  </div>
                );
              })}
            </div>
            {!!fields.length && !onlyOverrides && (
              <p className="rounded-b-xl border-t border-line bg-surface-muted px-4 py-3 text-xs leading-relaxed text-ink-muted sm:px-5">
                {scope
                  ? "Settings without an override follow the workspace defaults."
                  : "Unmarked settings follow the deployment default."}
              </p>
            )}
          </section>
          {!scope &&
            !onlyOverrides &&
            (flags.error ? (
              <ErrorNote error={flags.error} />
            ) : switches?.length && flags.data ? (
              <FeatureSwitches
                flags={switches}
                detailed={
                  detailed ||
                  switches.some(
                    (flag) => flag.key === query.trim().toLowerCase(),
                  )
                }
                enabled={flags.data.enabled}
                disabled={dirty || busy}
                refresh={async () => {
                  await Promise.all([flags.mutate(), snapshot.mutate()]);
                }}
              />
            ) : null)}
        </div>
      </div>

      {dirty || report?.warnings.length ? (
        <div
          className={clsx(
            "space-y-2 rounded-xl border border-line-strong bg-surface p-3 shadow-elevate-lg",
            dirty && "sticky bottom-2 z-30",
          )}
        >
          {report && (!report.valid || report.warnings.length > 0) && (
            <Notice
              role="alert"
              tone={report.valid ? "warning" : "error"}
              className="max-h-[20vh] overflow-auto"
              title={report.valid ? "Warnings" : "This change was refused"}
            >
              <ul className="mt-1 space-y-1">
                {[...report.errors, ...report.warnings].map((issue, index) => (
                  <li key={index}>
                    {issue.path && (
                      <button
                        type="button"
                        className="me-1.5 font-medium text-ink underline underline-offset-2"
                        onClick={() => jumpTo(issue.path)}
                      >
                        {issue.path}
                      </button>
                    )}
                    {issue.message}
                  </li>
                ))}
              </ul>
            </Notice>
          )}
          {dirty && (
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => setReview(true)}
                className="inline-flex min-h-9 items-center gap-2 text-[13px] font-semibold text-accent hover:underline"
              >
                Review {edited.length} change{edited.length === 1 ? "" : "s"}
                <Icon name="chevron-right" size={14} />
              </button>
              {invalid.length > 0 && (
                <button
                  type="button"
                  className="text-xs font-medium text-bad underline"
                  onClick={() => jumpTo(invalid[0])}
                >
                  Fix {invalid.length}{" "}
                  {invalid.length === 1 ? "field" : "fields"}
                </button>
              )}
              {report?.valid && (
                <span className="text-xs font-medium text-ok">Checked</span>
              )}
              <input
                aria-label="Reason for change"
                value={reason}
                disabled={busy}
                onChange={(event) => setReason(event.target.value)}
                placeholder="Reason for change (min. 4 characters)"
                className="min-w-0 flex-1 basis-full rounded-lg border border-line-strong bg-surface-sunken px-3 py-2 text-[13px] text-ink outline-none focus:border-accent focus:shadow-glow md:basis-60"
              />
              <button
                type="button"
                disabled={busy}
                onClick={clearDraft}
                className="px-1 py-2 text-[13px] font-medium text-ink-muted hover:text-ink"
              >
                Discard
              </button>
              <Button
                disabled={busy || invalid.length > 0}
                onClick={() => void validate()}
              >
                <CircleCheck size={15} aria-hidden />{" "}
                {checking ? "Checking…" : "Check"}
              </Button>
              <Button
                tone="primary"
                disabled={
                  busy || invalid.length > 0 || reason.trim().length < 4
                }
                onClick={() => void save()}
              >
                <Save size={15} aria-hidden />{" "}
                {action.busy ? "Saving…" : "Save"}
              </Button>
            </div>
          )}
        </div>
      ) : null}

      <Dialog
        open={review}
        onClose={() => setReview(false)}
        title="Review edits"
        description={scope ? "Assignment · " + scope : "Workspace defaults"}
        footer={
          <Button onClick={() => setReview(false)}>Back to editing</Button>
        }
      >
        <ul className="divide-y divide-line [overflow-wrap:anywhere]">
          {edited.map((path) => (
            <li key={path} className="space-y-2 py-3">
              <div className="flex items-baseline justify-between gap-3">
                <button
                  type="button"
                  className="text-start text-[13px] font-medium text-accent hover:underline"
                  onClick={() => jumpTo(path)}
                >
                  {groupLabel(path.split(".").slice(0, -1).join("."))} ·{" "}
                  {fieldLabel(path)} {units[path] && "(" + units[path] + ")"}
                </button>
                <button
                  type="button"
                  className="text-xs font-medium text-ink-muted hover:underline"
                  disabled={busy}
                  onClick={() => edit(path, null)}
                >
                  Undo
                </button>
              </div>
              <div className="grid grid-cols-2 gap-4 text-[13px]">
                <div className="text-ink-muted">
                  <span className="label block">Saved</span>
                  {readable(resolved[path])}
                </div>
                <div className="text-ink">
                  <span className="label block">
                    {draft[path].kind === "inherit" ? "Inherited" : "Proposed"}
                  </span>
                  {readable(value(path))}
                </div>
              </div>
              {problems[path] && (
                <p className="text-xs text-bad">{problems[path]}</p>
              )}
            </li>
          ))}
        </ul>
      </Dialog>
    </div>
  );
}
