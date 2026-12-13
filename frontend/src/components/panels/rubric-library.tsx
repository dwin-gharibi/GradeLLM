"use client";

import clsx from "clsx";
import {
  BookOpen,
  ChevronRight,
  CircleCheck,
  FilePlus2,
  FileText,
  History,
  Laptop,
  Presentation,
  Star,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { ExtensionHeader } from "@/components/extension-header";
import { Icon } from "@/components/icon";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { fetcher, request, type Me, type Paginated } from "@/lib/api";
import {
  fromTemplate,
  templates,
  uniqueKey,
  type Rubric,
} from "@/lib/rubric-builder";
import { Button, SelectInput, TextInput } from "./form";
import { RubricEditor } from "./rubric-editor";

async function listRubrics() {
  const rows: Rubric[] = [];
  let page = 1;
  while (true) {
    const result = await request<Paginated<Rubric>>(
      "/rubrics/?page_size=200&page=" + page++,
    );
    rows.push(...result.results);
    if (!result.next || !result.results.length || rows.length >= result.count)
      return rows;
  }
}

const templateIcons = {
  blank: FilePlus2,
  writing: FileText,
  project: Laptop,
  presentation: Presentation,
};
type Template = keyof typeof templates;

function TemplatePicker({ choose }: { choose: (key: Template) => void }) {
  return (
    <div className="divide-y divide-line">
      {(Object.keys(templates) as Template[]).map((key) => {
        const Glyph = templateIcons[key];
        return (
          <button
            type="button"
            key={key}
            onClick={() => choose(key)}
            className="group flex w-full items-center gap-4 px-2 py-4 text-start transition-colors hover:bg-surface-muted"
          >
            <Glyph aria-hidden className="shrink-0 text-accent" size={21} />
            <span className="flex-1">
              <span className="block text-sm font-semibold">
                {templates[key].title}
              </span>
              <span className="mt-0.5 block text-[13px] leading-relaxed text-ink-muted">
                {templates[key].description}
              </span>
            </span>
            <ChevronRight
              aria-hidden
              size={16}
              className="shrink-0 text-ink-muted group-hover:text-accent rtl:rotate-180"
            />
          </button>
        );
      })}
    </div>
  );
}

export function RubricLibrary({ settings = false }: { settings?: boolean }) {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const editable =
    permissions.includes("*") || permissions.includes("rubric.write");
  const { mutate } = useSWRConfig();
  const [selected, setSelected] = useState<string | null>(null);
  const [draft, setDraft] = useState<Rubric | null>(null);
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState<(() => void) | null>(null);
  const [showTemplates, setShowTemplates] = useState(false);
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState("");
  const catalog = useSWR(
    me.data ? ["rubric-library", me.data.active_tenant] : null,
    listRubrics,
    {
      revalidateOnFocus: !dirty,
    },
  );

  useEffect(() => {
    setSelected(new URLSearchParams(window.location.search).get("rubric"));
  }, []);

  if (catalog.error || me.error)
    return <ErrorNote error={catalog.error ?? me.error} />;
  const rows = catalog.data;
  if (!rows || !me.data) return <Loading />;

  const groups = new Map<string, Rubric[]>();
  for (const row of rows) {
    const list = groups.get(row.slug) ?? [];
    list.push(row);
    groups.set(row.slug, list);
  }
  for (const versions of groups.values())
    versions.sort((a, b) => b.version - a.version);
  const slugs = [...groups.keys()];
  const query = search.trim().toLowerCase();
  const shown = [...groups.values()]
    .map((versions) =>
      versions.find((row) =>
        [
          row.slug,
          row.title,
          ...row.criteria.map((criterion) => criterion.title),
        ].some((value) => value.toLowerCase().includes(query)),
      ),
    )
    .filter((row): row is Rubric => !!row)
    .sort(
      (first, second) =>
        Number(!!second.is_default) - Number(!!first.is_default) ||
        first.title.localeCompare(second.title, undefined, { numeric: true }),
    );
  const active =
    draft ??
    rows.find((row) => row.id === selected) ??
    rows.find((row) => row.is_default) ??
    rows.find((row) => !row.is_pipeline) ??
    rows[0];
  const versions = active?.id ? (groups.get(active.slug) ?? []) : [];
  const guard = (action: () => void) => {
    if (dirty) setPending(() => action);
    else action();
  };
  const select = (id: string | null) => {
    setDraft(null);
    setDirty(false);
    setSelected(id);
    setNotice("");
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("rubric", id);
    else url.searchParams.delete("rubric");
    window.history.replaceState(window.history.state, "", url);
  };
  const start = (template: Template) => {
    setShowTemplates(false);
    guard(() => {
      setNotice("");
      setDraft(fromTemplate(template, slugs));
    });
  };

  return (
    <div className="space-y-5">
      <ExtensionHeader
        scene="rubric"
        title="Rubrics"
        actions={
          editable && (
            <Button tone="primary" onClick={() => setShowTemplates(true)}>
              <Icon name="plus" size={16} /> New rubric
            </Button>
          )
        }
      >
        {settings && (
          <>
            <Link className="text-accent hover:underline" href="/settings">
              Settings
            </Link>{" "}
            ·{" "}
          </>
        )}
        {editable
          ? "Set the pass mark, allocate points and preview how each criterion is graded."
          : "Explore scoring criteria, evidence weights and past versions."}
      </ExtensionHeader>

      {notice && !dirty && (
        <p role="status" className="flex items-center gap-2 text-sm text-ok">
          <CircleCheck aria-hidden size={17} className="shrink-0" /> {notice}
        </p>
      )}
      {active ? (
        <div className="grid min-w-0 items-start gap-5 lg:grid-cols-[minmax(14rem,23%)_minmax(0,1fr)] lg:gap-6">
          <aside className="min-w-0 space-y-3 lg:sticky lg:top-20 lg:pt-2">
            <h2 className="flex items-center gap-2 text-base font-semibold tracking-tight">
              <BookOpen aria-hidden size={17} className="text-ink-muted" />
              Library{" "}
              <span className="ms-auto text-xs font-normal tabular-nums text-ink-muted">
                {query
                  ? shown.length + " of " + groups.size
                  : groups.size + " total"}
              </span>
            </h2>
            <div className="relative">
              <Icon
                name="search"
                size={16}
                className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
              />
              <TextInput
                type="search"
                aria-label="Search rubrics"
                value={search}
                placeholder="Rubric or criterion"
                className="ps-9"
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <ul className="max-h-44 space-y-1 overflow-y-auto lg:max-h-[clamp(10rem,calc(100dvh-22rem),38rem)]">
              {shown.map((row) => (
                <li key={row.slug}>
                  <button
                    type="button"
                    aria-current={
                      active.id && active.slug === row.slug ? "true" : undefined
                    }
                    onClick={() =>
                      row.id !== active.id && guard(() => select(row.id))
                    }
                    className={clsx(
                      "w-full rounded-e-lg border-s-2 px-3 py-3 text-start [overflow-wrap:anywhere]",
                      active.id && active.slug === row.slug
                        ? "border-accent bg-accent-soft text-accent"
                        : "border-transparent hover:bg-surface-muted",
                    )}
                  >
                    <span className="flex items-start justify-between gap-2 text-sm font-medium">
                      <span>{row.title}</span>
                      {row.is_default && (
                        <span title="Default rubric">
                          <Star
                            aria-hidden
                            size={14}
                            className="mt-0.5 shrink-0 fill-current text-warn"
                          />
                          <span className="sr-only">Default</span>
                        </span>
                      )}
                    </span>
                    <span className="mt-1 block text-xs text-ink-muted">
                      v{row.version} ·{" "}
                      {row.is_pipeline
                        ? "Pipeline"
                        : row.criteria.length +
                          (row.criteria.length === 1
                            ? " criterion"
                            : " criteria")}{" "}
                      · {row.total_points} pts
                    </span>
                  </button>
                </li>
              ))}
              {!shown.length && (
                <li className="p-2 text-[13px] text-ink-muted">
                  {query ? "No matching rubrics." : "No saved rubrics yet."}
                  {query && (
                    <button
                      type="button"
                      className="ms-2 font-medium text-accent hover:underline"
                      onClick={() => setSearch("")}
                    >
                      Clear search
                    </button>
                  )}
                </li>
              )}
            </ul>
            {!!active.id && (
              <div className="space-y-3 border-t border-line pt-3">
                <label
                  htmlFor="rubric-version"
                  className="flex items-center gap-2 text-[13px] font-medium"
                >
                  <History aria-hidden size={15} className="text-ink-muted" />{" "}
                  Rubric version
                </label>
                <SelectInput
                  id="rubric-version"
                  value={active.id}
                  onChange={(e) => {
                    const id = e.target.value;
                    guard(() => select(id));
                  }}
                >
                  {versions.map((row, i) => (
                    <option key={row.id} value={row.id}>
                      Version {row.version}
                      {i === 0 && " · latest"}
                      {row.is_default && " · default"}
                    </option>
                  ))}
                </SelectInput>
                <div className="text-xs text-ink-muted [overflow-wrap:anywhere]">
                  {active.slug}
                </div>
                {editable && !active.is_pipeline && (
                  <Button
                    className="w-full"
                    onClick={() =>
                      guard(() => {
                        setNotice("");
                        setDraft({
                          ...active,
                          id: "",
                          title: (active.title + " copy").slice(0, 255),
                          slug: uniqueKey(active.slug + "-copy", slugs),
                          version: 1,
                          fingerprint: "",
                          is_locked: false,
                          has_runs: false,
                          has_rubric_tests: false,
                          is_default: false,
                        });
                      })
                    }
                  >
                    <Icon name="copy" size={15} /> Duplicate rubric
                  </Button>
                )}
              </div>
            )}
          </aside>
          <div className="min-w-0 space-y-4">
            {active.is_pipeline && (
              <Card title="Published pipeline">
                <Link
                  className="text-sm text-accent hover:underline"
                  href={"/pipelines?version=" + active.id}
                >
                  Open pipeline · v{active.version}
                </Link>
              </Card>
            )}
            <RubricEditor
              key={active.id || active.criteria[0]?.id || active.slug}
              rubric={active}
              editable={editable && !active.is_pipeline}
              slugs={slugs}
              latestVersion={versions[0]?.version}
              onDirty={setDirty}
              onCancel={() => guard(() => select(selected))}
              onChanged={(saved) => {
                void catalog.mutate([
                  saved,
                  ...rows.filter((row) => row.id !== saved.id),
                ]);
                void mutate(
                  (key) =>
                    typeof key === "string" && key.startsWith("/rubrics/"),
                );
                setSearch("");
                select(saved.id);
                setNotice(
                  saved.title + " · Version " + saved.version + " saved.",
                );
              }}
            />
          </div>
        </div>
      ) : (
        <Card
          title="Your rubric library is empty"
          subtitle={
            editable
              ? "Choose a starting point. You can change every criterion and score."
              : undefined
          }
        >
          {editable ? (
            <TemplatePicker choose={start} />
          ) : (
            <p className="text-sm text-ink-muted">
              A workspace editor can add the first rubric.
            </p>
          )}
        </Card>
      )}

      <Dialog
        open={showTemplates}
        title="Create a rubric"
        description="Start with a template or write your own criteria."
        onClose={() => setShowTemplates(false)}
      >
        <TemplatePicker choose={start} />
      </Dialog>
      <ConfirmDialog
        open={!!pending}
        title="Discard unsaved changes?"
        tone="danger"
        confirmLabel="Discard changes"
        description="Your last saved version will stay in the library."
        onClose={() => setPending(null)}
        onConfirm={() => {
          pending?.();
          setPending(null);
        }}
      />
    </div>
  );
}
