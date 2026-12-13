"use client";

import clsx from "clsx";
import { useEffect, useRef } from "react";

import type { SearchGroup, SearchHit } from "@/lib/panels";

const GROUP_LABEL: Record<SearchGroup, string> = {
  run: "Runs",
  learner: "Learners",
  assignment: "Assignments",
  rubric: "Rubrics",
  evidence: "Evidence keys",
};

export function SearchList({
  hits,
  active,
  onActiveChange,
  onChoose,
  listId,
}: {
  hits: SearchHit[];
  active: number;
  onActiveChange: (index: number) => void;
  onChoose: (hit: SearchHit) => void;
  listId: string;
}) {
  const listRef = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const node = listRef.current?.querySelector<HTMLElement>(
      '[aria-selected="true"]',
    );
    node?.scrollIntoView?.({ block: "nearest" });
  }, [active]);

  let lastGroup: SearchGroup | null = null;

  return (
    <ul
      id={listId}
      ref={listRef}
      role="listbox"
      aria-label="Search results"
      className="max-h-[28rem] overflow-y-auto"
    >
      {hits.map((hit, index) => {
        const heading = hit.group !== lastGroup ? GROUP_LABEL[hit.group] : null;
        lastGroup = hit.group;
        return (
          <li role="presentation" key={`${hit.group}-${hit.id}`}>
            {heading && (
              <div
                aria-hidden
                className="border-b border-line px-3 pb-1 pt-3 first:pt-0"
              >
                <span className="label">{heading}</span>
              </div>
            )}
            <div
              id={`${listId}-option-${index}`}
              role="option"
              aria-selected={index === active}
              onMouseEnter={() => onActiveChange(index)}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => onChoose(hit)}
              className={clsx(
                "flex cursor-pointer items-baseline justify-between gap-4 px-4 py-3",
                index === active ? "bg-accent-soft" : "hover:bg-surface-muted",
              )}
            >
              <span className="min-w-0">
                <span
                  className={clsx(
                    "block truncate text-sm",
                    hit.group === "run" || hit.group === "evidence"
                      ? "font-mono text-xs text-ink"
                      : "text-ink",
                  )}
                >
                  {hit.title}
                </span>
                <span className="block truncate text-xs text-ink-muted">
                  {hit.detail}
                </span>
              </span>
              {index === active && (
                <kbd className="shrink-0 rounded-md border border-line px-1.5 py-0.5 font-mono text-[10px] text-ink-faint">
                  ↵
                </kbd>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function handleListKey(
  key: string,
  active: number,
  count: number,
): { index: number; choose: boolean; handled: boolean } {
  if (count === 0) return { index: active, choose: false, handled: false };
  switch (key) {
    case "ArrowDown":
      return { index: (active + 1) % count, choose: false, handled: true };
    case "ArrowUp":
      return {
        index: (active - 1 + count) % count,
        choose: false,
        handled: true,
      };
    case "Home":
      return { index: 0, choose: false, handled: true };
    case "End":
      return { index: count - 1, choose: false, handled: true };
    case "Enter":
      return { index: active, choose: true, handled: true };
    default:
      return { index: active, choose: false, handled: false };
  }
}
