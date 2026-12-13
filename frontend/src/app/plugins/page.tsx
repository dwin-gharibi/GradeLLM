"use client";
import { useExtensionManager } from "@/components/extension-actions";
import { useLibrary } from "@/components/library-preferences";

import { BrandIcon } from "@/components/brand-icon";
import { Icon } from "@/components/icon";

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import clsx from "clsx";
import { ExtensionHeader, FilterChip } from "@/components/extension-header";
import { SelectInput, TextInput } from "@/components/panels/form";
import { Empty, ErrorNote, Loading } from "@/components/primitives";
import {
  fetcher,
  type Capabilities,
  type Me,
  type SkillCatalogue,
  type ToolDescription,
} from "@/lib/api";

interface Entry {
  title: string;
  name: string;
  badge: string;
  summary: string;
  tone?: "neutral" | "ok" | "warn" | "bad";
  status: string;
  details: [string, string][];
  href: string;
  action: string;
}
const tones = {
  neutral: "bg-surface-muted text-ink-muted",
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
};

function entries(
  tools: ToolDescription[],
  skills: SkillCatalogue,
  cap: Capabilities,
): Record<string, Entry[]> {
  const inspection = new Map(
    skills.inspectors.map((item) => [item.tool, item.name]),
  );
  const list = (items: string[]) => items.join(", ") || "None";
  const availability = (ok: boolean) => ({
    status: ok ? "Available" : "Unavailable",
    tone: ok ? ("ok" as const) : ("neutral" as const),
  });
  return {
    "Agent tools": tools
      .map<Entry>((t) => {
        const skill = inspection.get(t.name);
        return {
          name: t.name,
          title: t.title,
          summary: t.summary,
          badge: skill ? "LAB" : t.name.startsWith("mcp_") ? "MCP" : "TOOL",
          status: t.risk === "none" ? "Standard" : t.risk + " risk",
          tone: t.risk === "none" ? "ok" : t.risk === "high" ? "bad" : "warn",
          details: [
            ["Granted by", list(t.granted_by)],
            ["Inputs", list(Object.keys(t.parameters?.properties ?? {}))],
            ["Sandbox", t.requires_sandbox ? "Required" : "Optional"],
            ["Scope", t.scope || "General"],
          ],
          href: skill ? "/skills?skill=" + skill : "/settings/graders",
          action: skill ? "Try in Skill Lab" : "Grader agents",
        };
      })
      .sort(
        (a, b) =>
          Number(inspection.has(b.name)) - Number(inspection.has(a.name)) ||
          a.title.localeCompare(b.title),
      ),
    Workers: cap.workers.map((w) => ({
      title: w.name,
      name: "v" + w.version,
      badge: "JOB",
      summary: w.accepts.length
        ? "Accepts " + list(w.accepts)
        : "Runs at the " + w.scope + " level.",
      status: w.costs_money ? "Metered" : w.scope,
      tone: w.costs_money ? "warn" : "neutral",
      details: [
        ["Scope", w.scope],
        ["Dependencies", list(w.depends_on)],
      ],
      href: "/pipelines",
      action: "Open pipelines",
    })),
    Judges: cap.judges.map((j) => ({
      title: j.name,
      name: "v" + j.version,
      badge: "JUDGE",
      summary: j.model || "Default model",
      ...availability(j.available),
      details: [["Model", j.model || "Default"]],
      href: j.available ? "/judge" : "/capabilities",
      action: j.available ? "Judge anything" : "Check capabilities",
    })),
    Media: (["ocr", "stt", "tts"] as const).flatMap((key) =>
      cap[key].map<Entry>((p) => ({
        title: p.name,
        name: "v" + p.version,
        badge: key.toUpperCase(),
        summary:
          {
            ocr: "Text recognition",
            stt: "Speech to text",
            tts: "Text to speech",
          }[key] +
          " · " +
          (p.languages.join(", ") || "Auto"),
        ...availability(p.available),
        details: [
          ["Priority", String(p.priority)],
          ["Cost", p.costs_money ? "Metered" : "Unmetered"],
          ["Status", p.reason || "Ready"],
        ],
        href: "/capabilities",
        action: "Provider details",
      })),
    ),
  };
}

export default function PluginsPage() {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const tools = useSWR<{ tools: ToolDescription[] }>("/tools/", fetcher);
  const cap = useSWR<Capabilities>("/capabilities/", fetcher);
  const skills = useSWR<SkillCatalogue>("/skills/", fetcher);
  const [group, setGroup] = useState("All");
  const [status, setStatus] = useState("");
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const [compact, setCompact] = useState(false);
  const [query, setQuery] = useState("");
  const manager = useExtensionManager(skills.data?.inspectors, me);
  const library = useLibrary(me);
  const error = tools.error || cap.error || skills.error;
  if (error) return <ErrorNote error={error} />;
  if (!tools.data || !cap.data || !skills.data) return <Loading />;
  const groups = entries(tools.data.tools, skills.data, cap.data);
  const entriesByGroup = Object.entries(groups).flatMap(([group, items]) =>
    items.map((item) => ({
      ...item,
      group,
      id:
        group === "Agent tools"
          ? item.name
          : JSON.stringify([group, item.title, item.name]),
    })),
  );
  const statuses = Array.from(
    new Set(entriesByGroup.map((item) => item.status)),
  ).sort();
  const words = query.trim().toLowerCase().split(/\s+/);
  const filtered = library
    .visible(entriesByGroup, (item) => item.id)
    .filter((item) => {
      if (pinnedOnly && !library.pinned(item.id)) return false;
      if (status && item.status !== status) return false;
      const searchable = [
        item.group,
        item.name,
        item.title,
        item.summary,
        item.status,
        item.badge,
        ...item.details.map(([, value]) => value),
      ]
        .join(" ")
        .toLowerCase();
      return words.every((word) => searchable.includes(word));
    });
  const items =
    group === "All"
      ? filtered
      : filtered.filter((item) => item.group === group);
  function resetFilters() {
    setQuery("");
    setGroup("All");
    setStatus("");
    setPinnedOnly(false);
  }
  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene="build"
        title="Plugin Library"
        actions={
          <>
            {(me?.permissions ?? me?.scopes ?? []).some(
              (p) => p === "*" || p === "tenant.manage",
            ) && (
              <Link
                href="/extensions"
                className="me-2 rounded-md bg-accent px-3 py-1.5 font-medium text-white hover:brightness-110"
              >
                Custom extensions
              </Link>
            )}
            <Link href="/skills" className="text-accent hover:underline">
              Try a skill
            </Link>
            <span aria-hidden className="text-ink-faint">
              ·
            </span>
            <Link
              href="/integrations?view=catalog"
              className="text-accent hover:underline"
            >
              Connector catalog
            </Link>
          </>
        }
      >
        Check what each tool accepts, which reviewers can use it and which
        providers are available.
      </ExtensionHeader>
      {manager.dialog}
      {library.restore(entriesByGroup)}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 basis-64">
            <Icon
              name="search"
              className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
              size={16}
            />
            <TextInput
              aria-label="Search plugins"
              type="search"
              placeholder="Search tools, formats or model names"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="ps-9"
            />
          </div>
          <div className="min-w-0 max-w-full">
            <SelectInput
              aria-label="Filter by status"
              value={status}
              onChange={(event) => setStatus(event.target.value)}
            >
              <option value="">All statuses</option>
              {statuses.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </SelectInput>
          </div>
          <FilterChip
            active={pinnedOnly}
            onClick={() => setPinnedOnly(!pinnedOnly)}
          >
            <Icon name="pin" className="me-1 inline" size={14} /> Pinned only
          </FilterChip>
          <FilterChip active={compact} onClick={() => setCompact(!compact)}>
            <Icon name="queue" className="me-1 inline" size={15} /> List view
          </FilterChip>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {["All", ...Object.keys(groups)].map((key) => (
            <FilterChip
              key={key}
              active={group === key}
              onClick={() => setGroup(key)}
            >
              {key}{" "}
              <span className="ms-1 text-xs tabular-nums">
                {key === "All"
                  ? filtered.length
                  : filtered.filter((item) => item.group === key).length}
              </span>
            </FilterChip>
          ))}
          {(query || status || pinnedOnly || group !== "All") && (
            <button
              type="button"
              className="ms-auto px-2 py-1.5 text-xs font-medium text-accent hover:underline"
              onClick={resetFilters}
            >
              Clear filters
            </button>
          )}
        </div>
      </div>
      <p role="status" className="sr-only">
        {items.length} matches in {group}
      </p>
      {!items.length ? (
        <Empty>
          {pinnedOnly
            ? "No pinned plugins match. Pin a tool to keep it at the top of your library."
            : "No matches. Try another category or clear the filters."}
        </Empty>
      ) : (
        <div
          className={
            compact
              ? "panel divide-y divide-line"
              : "grid items-start gap-3 md:grid-cols-2 xl:grid-cols-3"
          }
        >
          {items.map((item) => (
            <article
              className={clsx(
                "min-w-0 p-4",
                compact
                  ? "grid items-center gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)_minmax(0,2fr)]"
                  : "flex flex-col gap-3 self-stretch rounded-xl border border-line bg-surface shadow-elevate transition-colors hover:border-line-strong",
              )}
              key={item.id + item.badge}
            >
              <div
                className={clsx(
                  "flex flex-wrap items-center gap-2",
                  !compact && "justify-between",
                )}
              >
                <div className="flex items-center gap-2">
                  <BrandIcon
                    name={item.name.startsWith("v") ? item.title : item.name}
                    category={item.badge}
                    size={34}
                  />
                  <span
                    className={clsx(
                      "rounded-md px-2 py-1 font-mono text-[11px] font-semibold",
                      item.badge === "LAB"
                        ? "bg-annotate-soft text-annotate"
                        : "bg-accent-soft text-accent",
                    )}
                  >
                    {(
                      {
                        LAB: "Inspection",
                        TOOL: "Agent tool",
                        JOB: "Worker",
                        JUDGE: "Judge",
                      } as Record<string, string>
                    )[item.badge] ?? item.badge}
                  </span>
                </div>
                <span
                  className={clsx(
                    "rounded-md px-2 py-1 text-[11px] font-medium",
                    tones[item.tone ?? "neutral"],
                  )}
                >
                  {item.status}
                </span>
              </div>
              <div>
                <h2 className="font-semibold tracking-tight">{item.title}</h2>
                <p className="mt-1 font-mono text-[11px] text-ink-faint">
                  {item.name}
                </p>
              </div>
              <p className="text-[13px] leading-relaxed text-ink-muted">
                {item.summary}
              </p>
              <div
                className={clsx(
                  "flex flex-wrap items-baseline gap-2 text-xs",
                  !compact &&
                    "mt-auto justify-between border-t border-line pt-3",
                )}
              >
                <Link
                  href={item.href}
                  className="font-medium text-accent hover:underline"
                  aria-label={item.action + " · " + item.title}
                >
                  {item.action}
                </Link>
                <details className="text-ink-muted open:w-full">
                  <summary className="cursor-pointer rounded-sm hover:text-ink">
                    Details
                  </summary>
                  <dl className="mt-2 space-y-2 rounded-md bg-surface-muted p-3">
                    {item.details.map(([label, value]) => (
                      <div key={label}>
                        <dt className="font-medium text-ink">{label}</dt>
                        <dd className="mt-0.5">{value}</dd>
                      </div>
                    ))}
                  </dl>
                </details>
              </div>
              <div
                className={clsx(
                  "flex flex-wrap items-center gap-1",
                  compact ? "sm:col-span-2 sm:justify-end" : "justify-between",
                )}
              >
                {library.buttons(item.id, item.title)}
                {item.group === "Agent tools" && manager.actions(item.name)}
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
