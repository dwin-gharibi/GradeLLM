"use client";

import { useEffect, useState } from "react";
import useSWR from "swr";

import { Icon } from "@/components/icon";
import { fetcher, type Me } from "@/lib/api";
import { Button } from "@/components/panels/form";

export function useCohortAccess() {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  return { me, can };
}

export function useSearchTerm(value: string) {
  const [term, setTerm] = useState(value.trim());
  useEffect(() => {
    const timer = window.setTimeout(() => setTerm(value.trim()), 250);
    return () => window.clearTimeout(timer);
  }, [value]);
  return term;
}

export const filterStyle =
  "h-10 min-w-0 max-w-full rounded-lg border border-line bg-surface px-3 text-[13px] text-ink focus:border-accent";

export const actionLink =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-line bg-surface px-3 py-2 text-[13px] font-medium text-accent hover:border-accent hover:bg-accent-soft";

export function SearchBox({
  label,
  hint,
  value,
  onChange,
}: {
  label: string;
  hint: string;
  value: string;
  onChange: (next: string) => void;
}) {
  return (
    <div className="relative min-w-0 flex-[1_1_15rem]">
      <Icon
        name="search"
        size={16}
        className="pointer-events-none absolute start-3 top-3 text-ink-muted"
      />
      <input
        type="search"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-label={label}
        placeholder={hint}
        className={filterStyle + " w-full ps-9 placeholder:text-ink-faint"}
      />
    </div>
  );
}

export function Initials({ name }: { name: string }) {
  const words = name.trim().split(/\s+/);
  const letters = [words[0], words.length > 1 ? words.at(-1) : ""]
    .map((word) => Array.from(word || "")[0])
    .join("")
    .toUpperCase();

  return (
    <span
      aria-hidden
      className={`inline-grid size-9 shrink-0 place-items-center rounded-full text-xs font-semibold border border-line bg-surface-muted text-ink-muted`}
    >
      {letters || "?"}
    </span>
  );
}

export function Pager({
  data,
  page,
  onChange,
  label,
}: {
  data: { next: string | null; previous: string | null };
  page: number;
  onChange: (next: number) => void;
  label: string;
}) {
  if (!data.next && !data.previous) return null;
  return (
    <nav
      aria-label={label}
      className="mt-3 flex flex-wrap items-center justify-between gap-2"
    >
      <Button
        onClick={() => onChange(page - 1)}
        disabled={!data.previous}
        tone="quiet"
      >
        Previous
      </Button>
      <span className="text-xs text-ink-muted">Page {page}</span>
      <Button
        onClick={() => onChange(page + 1)}
        disabled={!data.next}
        tone="quiet"
      >
        Next
      </Button>
    </nav>
  );
}

export function canGradeWork(can: (permission: string) => boolean) {
  return [
    "rubric.read",
    "submission.read",
    "submission.write",
    "run.execute",
    "run.read",
  ].every(can);
}
