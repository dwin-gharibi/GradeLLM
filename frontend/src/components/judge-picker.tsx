"use client";

import { useState } from "react";
import clsx from "clsx";

import { BrandIcon } from "@/components/brand-icon";
import { TextInput } from "@/components/panels/form";
import type { JudgeDescription } from "@/lib/api";
import { judgeSource } from "@/lib/judge-source";

export function panelDefaults(
  configured: string[],
  usable: JudgeDescription[],
) {
  const names = [...new Set(configured)];
  const requested =
    names.length > 1 ? names.filter((name) => name !== "heuristic") : names;
  const available = new Set(usable.map((judge) => judge.name));
  return {
    selected: requested.filter((name) => available.has(name)),
    missing: requested.filter((name) => !available.has(name)),
  };
}

function toggle(selected: string[], name: string) {
  if (selected.includes(name)) return selected.filter((one) => one !== name);
  if (name === "heuristic") return [name];
  return [...selected.filter((one) => one !== "heuristic"), name];
}

export function JudgeIdentity({ judge }: { judge: JudgeDescription }) {
  const offline = judge.name === "heuristic";
  const inputs = judge.native_media
    ? judge.native_media_kinds?.join(", ") || "Multimedia"
    : "Text only";
  return (
    <>
      <BrandIcon name={judge.name} size={28} category="JUDGE" />
      <span className="min-w-0 flex-1 space-y-0.5">
        <span className="flex flex-wrap items-baseline justify-between gap-x-2">
          <span className="text-[13px] font-medium text-ink">{judge.name}</span>
          <span
            className={clsx(
              "text-xs font-medium",
              offline ? "text-warn" : "text-accent",
            )}
          >
            {judgeSource(judge.name, judge.provider)}
          </span>
        </span>
        <span className="block text-xs leading-4 text-ink-muted">
          {judge.model}
        </span>
        <span className="block text-xs leading-4 text-ink-muted first-letter:uppercase">
          {offline ? "Local rules replace model judges" : inputs}
          {judge.costs_money && " · Metered"}
        </span>
      </span>
    </>
  );
}

export function JudgePicker({
  usable,
  defaults,
  choice,
  onChange,
  limit,
  scope = "workspace",
}: {
  usable: JudgeDescription[];
  defaults: ReturnType<typeof panelDefaults>;
  choice: string[] | null;
  onChange: (choice: string[] | null) => void;
  limit?: number;
  scope?: string;
}) {
  const [search, setSearch] = useState("");
  const selected = choice ?? defaults.selected;
  const searchable = usable.length > 5;
  const query = searchable ? search.trim().toLowerCase() : "";
  const visible = usable
    .filter((judge) =>
      [judge.name, judge.model, judgeSource(judge.name, judge.provider)]
        .join(" ")
        .toLowerCase()
        .includes(query),
    )
    .sort((a, b) => {
      const rank = (name: string) =>
        defaults.selected.includes(name) ? 0 : name === "heuristic" ? 2 : 1;
      return rank(a.name) - rank(b.name);
    });

  return (
    <div className="min-w-0 space-y-2 [overflow-wrap:anywhere]">
      {!usable.some((judge) => judge.name !== "heuristic") ? (
        <p role="status" className="text-[13px] leading-5 text-warn">
          No language models are available. Ask a workspace administrator to
          connect a provider.
        </p>
      ) : !choice && defaults.missing.length > 0 ? (
        <p role="status" className="text-[13px] leading-5 text-warn">
          {defaults.missing.join(", ")}{" "}
          {defaults.missing.length === 1 ? "is" : "are"} unavailable.{" "}
          {selected.length
            ? "Check the remaining selection."
            : "Choose another judge."}
        </p>
      ) : null}
      {searchable && (
        <TextInput
          data-judge-search
          type="search"
          aria-label="Search judges, models or providers"
          placeholder="Find a judge, model or provider"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      )}
      {usable.length > 0 && (
        <div className="flex min-h-7 flex-wrap items-center justify-between gap-1 text-xs text-ink-muted">
          <span role="status">
            {selected.length
              ? choice
                ? `${selected.length} selected`
                : `${selected.length} ${scope} default${selected.length === 1 ? "" : "s"}`
              : "Select a judge to continue"}
          </span>
          {choice &&
            defaults.selected.length > 0 &&
            (limit === undefined || defaults.selected.length <= limit) && (
              <button
                type="button"
                className="min-h-7 font-medium text-accent hover:underline"
                onClick={() => {
                  setSearch("");
                  onChange(null);
                }}
              >
                Use defaults
              </button>
            )}
        </div>
      )}
      {visible.length > 0 ? (
        <ul
          aria-label="Available judges"
          className="grid max-h-64 grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-x-3 gap-y-1 overflow-y-auto overscroll-contain"
        >
          {visible.map((judge) => {
            const checked = selected.includes(judge.name);
            const next = toggle(selected, judge.name);
            const disabled =
              !checked && limit !== undefined && next.length > limit;
            return (
              <li className="min-w-0" key={judge.name}>
                <label
                  className={clsx(
                    "flex h-full items-center gap-2 rounded-md px-2 py-2.5 focus-within:ring-2 focus-within:ring-inset focus-within:ring-accent",
                    disabled
                      ? "cursor-not-allowed opacity-60"
                      : "cursor-pointer",
                    checked
                      ? "bg-accent-soft"
                      : !disabled && "hover:bg-surface-muted",
                  )}
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 shrink-0"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => onChange(next)}
                  />
                  <JudgeIdentity judge={judge} />
                </label>
              </li>
            );
          })}
        </ul>
      ) : query ? (
        <p role="status" className="py-2 text-[13px] text-ink-muted">
          No matching judges.{" "}
          <button
            type="button"
            className="min-h-7 font-medium text-accent hover:underline"
            onClick={() => setSearch("")}
          >
            Clear search
          </button>
        </p>
      ) : null}
    </div>
  );
}
