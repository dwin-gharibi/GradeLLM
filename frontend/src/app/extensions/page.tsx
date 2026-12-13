"use client";
import {
  Bot,
  FlaskConical,
  ListChecks,
  Pause,
  Play,
  Plus,
  Server,
  TextSearch,
} from "lucide-react";
import { ConfirmDialog } from "@/components/ui/dialog";
import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";

import { ExtensionHeader } from "@/components/extension-header";
import {
  Button,
  FormErrors,
  TextInput,
  SelectInput,
} from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { fetcher, request, type SkillCatalogue } from "@/lib/api";
import { useAction } from "@/lib/use-action";

import { useExtensionManager } from "@/components/extension-actions";
import {
  types,
  path,
  refresh,
  type Definition,
  type Kind,
} from "@/lib/extensions";
import { type ReactNode } from "react";

const glyph = { skill: TextSearch, plugin: ListChecks, mcp: Server };
const start = {
  skill: "Find missing sections or flag unfinished text such as TODO.",
  plugin: "Check a file’s structure and required phrases together.",
  mcp: "Give reviewers a fixed reference from a trusted server.",
};

export default function ExtensionsPage() {
  const catalog = useSWR<SkillCatalogue>("/skills/", fetcher);
  const { items, create, actions, dialog } = useExtensionManager(
    catalog.data?.inspectors,
    undefined,
    true,
  );
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [order, setOrder] = useState("updated");
  if (items.error || catalog.error)
    return <ErrorNote error={items.error ?? catalog.error} />;
  if (!items.data || !catalog.data) return <Loading />;
  const labels = new Map(
    [...catalog.data.inspectors, ...items.data].map((item) => [
      item.name,
      item.title,
    ]),
  );
  const dependents = new Map<string, Definition[]>();
  for (const item of items.data) {
    if (item.kind !== "plugin") continue;
    for (const key of item.checks) {
      const list = dependents.get(key) ?? [];
      list.push(item);
      dependents.set(key, list);
    }
  }
  const paused = new Set(
    items.data.filter((item) => !item.is_active).map((item) => item.name),
  );
  const filtered = items.data
    .filter(
      (item) =>
        (filter === "all" ||
          (filter === "paused"
            ? !item.is_active
            : filter === "active"
              ? item.is_active
              : item.kind === filter)) &&
        [
          item.title,
          item.description,
          item.kind,
          item.tool,
          ...item.checks.map((key) => labels.get(key) ?? key),
          ...item.terms,
          ...(item.avoid_terms ?? []),
          item.remote_tool,
        ]
          .join(" ")
          .toLowerCase()
          .includes(query.trim().toLowerCase()),
    )
    .sort((a, b) =>
      order === "name"
        ? a.title.localeCompare(b.title)
        : b.updated_at.localeCompare(a.updated_at),
    );
  return (
    <div className="mx-auto min-w-0 max-w-6xl space-y-5 [overflow-wrap:anywhere] [&_.scene-header]:py-0">
      <ExtensionHeader
        title="Custom extensions"
        scene="build"
        actions={
          <>
            <Link
              className="inline-flex items-center gap-1.5 text-accent hover:underline"
              href="/skills"
            >
              <FlaskConical aria-hidden size={15} /> Skill Lab
            </Link>
            <Link
              className="ms-2 inline-flex items-center gap-1.5 text-accent hover:underline"
              href="/settings/graders"
            >
              <Bot size={15} aria-hidden /> Grader agents
            </Link>
          </>
        }
      >
        Build a check for your course, try it on a sample and assign it to a
        grader.
      </ExtensionHeader>
      <div className="grid min-w-0 divide-y divide-line border-y border-line md:grid-cols-3 md:divide-x md:divide-y-0">
        {(Object.keys(types) as Kind[]).map((kind) => {
          const item = types[kind];
          const Glyph = glyph[kind];
          return (
            <div key={kind} className="relative min-w-0 hover:bg-surface-muted">
              <button
                type="button"
                aria-describedby={`extension-${kind}`}
                onClick={() => create(kind)}
                className="group flex min-w-0 w-full items-start gap-3 px-3 pt-4 pb-1 text-start after:absolute after:inset-0 sm:px-4"
              >
                <Glyph
                  size={19}
                  aria-hidden
                  className="mt-0.5 shrink-0 text-accent"
                />
                <span className="min-w-0 flex-1">
                  <span className="flex items-center justify-between gap-2 text-sm font-semibold group-hover:text-accent">
                    {item.button}
                    <Plus
                      size={16}
                      aria-hidden
                      className="shrink-0 text-ink-muted group-hover:text-accent"
                    />
                  </span>
                </span>
              </button>
              <p
                id={`extension-${kind}`}
                className="px-3 pb-4 ps-[43px] text-[13px] leading-relaxed text-ink-muted sm:px-4 sm:ps-[47px]"
              >
                {start[kind]}
              </p>
            </div>
          );
        })}
      </div>
      <section className="min-w-0">
        <h2 className="text-base font-semibold">
          In this workspace{" "}
          <span className="ms-1 text-sm font-normal text-ink-muted">
            {filtered.length} of {items.data.length}
          </span>
        </h2>
        {items.data.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            <div className="min-w-0 flex-[1_1_210px]">
              <TextInput
                type="search"
                aria-label="Search extensions"
                placeholder="Search names, checks or terms"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            <div className="min-w-0">
              <SelectInput
                aria-label="Filter extensions"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              >
                <option value="all">All extensions</option>
                <option value="skill">Skills</option>
                <option value="plugin">Plugins</option>
                <option value="mcp">MCP servers</option>
                <option value="active">Active</option>
                <option value="paused">Paused</option>
              </SelectInput>
            </div>
            <div className="min-w-0">
              <SelectInput
                aria-label="Sort extensions"
                value={order}
                onChange={(event) => setOrder(event.target.value)}
              >
                <option value="updated">Recently updated</option>
                <option value="name">Name A–Z</option>
              </SelectInput>
            </div>
          </div>
        )}
        {items.data.length > 0 && !filtered.length && (
          <p role="status" className="mt-4 text-sm text-ink-muted">
            No matching extensions.{" "}
            <button
              type="button"
              className="font-medium text-accent underline"
              onClick={() => {
                setFilter("all");
                setQuery("");
              }}
            >
              Clear filters
            </button>
          </p>
        )}
        {!items.data.length && (
          <div className="mt-3 flex flex-wrap items-start justify-between gap-4 rounded-lg bg-surface-muted/60 p-5">
            <div className="min-w-0 max-w-md">
              <h3 className="text-sm font-medium">Try a report checklist</h3>
              <p className="mt-1 text-[13px] leading-relaxed text-ink-muted">
                Start with a skill that looks for Methods and Results. Run the
                sample to see which section is missing. You can edit every field
                before saving.
              </p>
            </div>
            <Button
              tone="primary"
              onClick={() =>
                create("skill", {
                  title: "Report checklist",
                  description:
                    "Check report sections and flag unfinished passages.",
                  terms: ["Methods", "Results"],
                  avoid_terms: ["TODO"],
                  match_mode: "whole_word",
                  case_sensitive: false,
                  sample: "# Methods\nWe repeated the trial three times.\nTODO",
                  instructions:
                    "Read each section before deciding whether it satisfies the rubric.",
                  checks: [],
                })
              }
            >
              Try this example
            </Button>
          </div>
        )}
        <div className="mt-2 divide-y divide-line">
          {filtered.map((item) => (
            <ExtensionRow
              key={item.id + item.updated_at}
              item={item}
              labels={labels}
              dependents={dependents.get(item.name) ?? []}
              blocked={item.checks.filter(
                (key) => paused.has(key) || !labels.has(key),
              )}
              controls={actions(item.tool)}
            />
          ))}
        </div>
      </section>
      {dialog}
    </div>
  );
}

function ExtensionRow({
  item,
  labels,
  dependents,
  blocked,
  controls,
}: {
  item: Definition;
  labels: Map<string, string>;
  dependents: Definition[];
  blocked: string[];
  controls: ReactNode;
}) {
  const action = useAction<unknown>();
  const [result, setResult] = useState("");
  const [confirmPause, setConfirmPause] = useState(false);
  const activePlugins = dependents.filter((plugin) => plugin.is_active);
  const Glyph = glyph[item.kind];
  const avoid = item.avoid_terms ?? [];
  async function toggle() {
    await action.run(
      () =>
        request(path(item), {
          method: "PATCH",
          body: JSON.stringify({ is_active: !item.is_active }),
        }),
      {
        success: item.is_active ? "Paused." : "Resumed.",
        failure: "Could not update the extension",
        revalidate: refresh,
        onDone: () => setConfirmPause(false),
      },
    );
  }
  return (
    <article className="space-y-3 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-[1_1_255px]">
          <div className="flex flex-wrap items-center gap-2">
            <Glyph size={16} aria-hidden className="text-ink-muted" />
            <h3 className="text-[15px] font-semibold">{item.title}</h3>
            <span className="text-xs text-ink-muted">
              {types[item.kind].title}
            </span>
            {!item.is_active && (
              <span className="rounded-md bg-warn-soft px-2 py-1 text-[11px] text-warn">
                Paused
              </span>
            )}
          </div>
          <p className="mt-1.5 text-[13px] text-ink-muted">
            {item.description}
          </p>
          <p className="mt-2 text-xs text-ink-muted">
            {item.kind === "skill"
              ? [
                  item.terms.length + " required",
                  avoid.length + " to avoid",
                  item.match_mode === "whole_word"
                    ? "Whole words"
                    : "Substrings",
                  item.case_sensitive ? "Case sensitive" : "Ignores case",
                ].join(" · ")
              : item.kind === "plugin"
                ? item.checks.length +
                  (item.checks.length === 1 ? " check" : " checks")
                : item.remote_tool}
            {" · Updated "}
            <time dateTime={item.updated_at}>
              {new Date(item.updated_at).toLocaleDateString()}
            </time>
          </p>
          {blocked.length > 0 && (
            <p className="mt-2 text-[13px] text-warn">
              Resume or remove{" "}
              {blocked
                .map((name) => labels.get(name) ?? "the unavailable check")
                .join(", ")}{" "}
              before resuming this plugin.
            </p>
          )}
          {dependents.length > 0 && (
            <p className="mt-2 text-[13px] text-ink-muted">
              Used by {dependents.map((plugin) => plugin.title).join(", ")}.
            </p>
          )}
          {item.kind !== "mcp" && (
            <details className="mt-2 text-xs text-ink-muted">
              <summary className="cursor-pointer font-medium text-accent">
                Review definition
              </summary>
              {item.kind === "skill" ? (
                <div className="mt-1 space-y-1.5 leading-relaxed">
                  {item.terms.length > 0 && (
                    <p>
                      <strong>Required</strong> · {item.terms.join(" · ")}
                    </p>
                  )}
                  {avoid.length > 0 && (
                    <p>
                      <strong>Avoid</strong> · {avoid.join(" · ")}
                    </p>
                  )}
                </div>
              ) : (
                <ol className="mt-1 list-decimal space-y-1 ps-4">
                  {item.checks.map((name) => (
                    <li key={name}>
                      {labels.get(name) ?? "Unavailable check"}
                    </li>
                  ))}
                </ol>
              )}
              {item.instructions && (
                <p className="mt-2 whitespace-pre-wrap">{item.instructions}</p>
              )}
            </details>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {item.is_active &&
            !blocked.length &&
            (item.kind === "mcp" ? (
              <Button
                disabled={action.busy}
                onClick={async () => {
                  setResult("");
                  await action.run(
                    () =>
                      request<{ text: string }>(path(item) + "test/", {
                        method: "POST",
                      }),
                    {
                      success: "Reference received.",
                      failure: "MCP call failed",
                      onDone: (data) =>
                        setResult((data as { text: string }).text),
                    },
                  );
                }}
              >
                Test tool
              </Button>
            ) : (
              <Link
                className="inline-flex min-h-9 items-center gap-1.5 px-1 text-[13px] font-medium text-accent hover:underline"
                href={"/skills?skill=" + item.name}
              >
                <FlaskConical size={15} aria-hidden /> Try in Skill Lab
              </Link>
            ))}
          {controls}
          <Button
            disabled={action.busy || (!item.is_active && !!blocked.length)}
            onClick={() =>
              item.is_active && activePlugins.length
                ? setConfirmPause(true)
                : void toggle()
            }
          >
            {item.is_active ? (
              <Pause size={14} aria-hidden />
            ) : (
              <Play size={14} aria-hidden />
            )}
            {item.is_active ? "Pause" : "Resume"}
          </Button>
          <ConfirmDialog
            open={confirmPause}
            title={"Pause " + item.title + "?"}
            description={
              "This will also pause " +
              activePlugins.map((plugin) => plugin.title).join(", ") +
              "."
            }
            consequence="After resuming the skill, review and resume each plugin separately."
            busy={action.busy}
            onClose={() => setConfirmPause(false)}
            onConfirm={toggle}
            confirmLabel="Pause skill and plugins"
          />
        </div>
      </div>
      <FormErrors error={action.error} />
      {result && (
        <pre
          role="status"
          className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-surface-muted p-3 text-xs"
        >
          {result}
        </pre>
      )}
    </article>
  );
}
