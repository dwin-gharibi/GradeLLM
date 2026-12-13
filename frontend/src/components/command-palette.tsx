"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";
import type { Me } from "@/lib/api";
import { Dialog } from "@/components/ui/dialog";
import { Icon } from "@/components/icon";
import {
  NavigationIcon,
  OPEN_COMMANDS,
  navigationGroups,
  type NavItem,
} from "./nav";

type Command = NavItem & { group: string };

const editors: Command[] = [
  {
    href: "/settings/assignments",
    label: "Edit assignments",
    detail: "Change a question or its grading settings",
    icon: "edit",
    group: "Coursework",
  },
  {
    href: "/settings/rubrics",
    label: "Edit rubrics and criteria",
    detail: "Update weights and scoring instructions",
    icon: "edit",
    group: "Coursework",
  },
];

function optionId(listId: string, command: Command) {
  return (
    listId + "-" + (command.href.slice(1).replaceAll("/", "-") || "dashboard")
  );
}

function rank(command: Command, needle: string): number {
  const title = command.label.toLowerCase();
  if (title === needle || command.href === "/" + needle) return 0;
  if (title.startsWith(needle)) return 1;
  if (title.includes(needle)) return 2;
  const text = [title, command.group, command.detail, command.href]
    .join(" ")
    .toLowerCase();
  return needle.split(/\s+/).every((term) => text.includes(term)) ? 3 : -1;
}

export function CommandPalette({ me }: { me?: Me }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const listId = useId();

  const matches = useMemo(() => {
    const commands = navigationGroups(me)
      .flatMap((group) =>
        group.links.map((item) => ({ ...item, group: group.title })),
      )
      .concat(editors);
    const needle = query.trim().toLowerCase();
    if (!needle) return commands;
    return commands
      .map((command) => ({ command, score: rank(command, needle) }))
      .filter(({ score }) => score >= 0)
      .sort((a, b) => a.score - b.score)
      .map(({ command }) => command);
  }, [me, query]);

  useEffect(() => {
    const show = () => {
      if (document.querySelector('[role="dialog"]')) return;
      setQuery("");
      setIndex(0);
      setOpen(true);
    };
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        if (!open && document.querySelector('[role="dialog"]')) return;
        event.preventDefault();
        if (open) setOpen(false);
        else show();
      }
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_COMMANDS, show);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener(OPEN_COMMANDS, show);
    };
  }, [open]);

  const current = Math.min(index, matches.length - 1);
  const active = matches[current];
  const activeId = active ? optionId(listId, active) : undefined;
  useEffect(() => {
    if (open && activeId)
      document.getElementById(activeId)?.scrollIntoView({ block: "nearest" });
  }, [open, activeId]);

  function choose(command: Command) {
    setOpen(false);
    router.push(
      command.href === "/integrations"
        ? "/integrations?view=catalog"
        : command.href,
    );
  }

  return (
    <Dialog open={open} onClose={() => setOpen(false)} title="Command palette">
      <div className="command-search">
        <Icon name="search" size={17} />
        <input
          role="combobox"
          aria-autocomplete="list"
          aria-controls={listId}
          aria-activedescendant={activeId}
          aria-expanded="true"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || !matches.length) return;
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setIndex(
                (i) =>
                  (i + (event.key === "ArrowDown" ? 1 : -1) + matches.length) %
                  matches.length,
              );
            } else if (event.key === "Enter" && active) {
              event.preventDefault();
              choose(active);
            }
          }}
          placeholder="Find a page or action…"
          aria-label="Search commands"
          className="w-full rounded-lg border border-line-strong bg-surface-sunken ps-10 pe-3 py-2.5 text-sm text-ink placeholder:text-ink-faint"
        />
      </div>
      {matches.length === 0 && (
        <p role="status" className="py-6 text-center text-sm text-ink-muted">
          No matching commands. Try a page name or a shorter search.
        </p>
      )}
      <ul
        id={listId}
        role="listbox"
        aria-label="Matching commands"
        className="command-results"
      >
        {matches.map((command, position) => (
          <li key={command.href} role="presentation">
            <button
              id={optionId(listId, command)}
              type="button"
              role="option"
              tabIndex={-1}
              aria-selected={position === current}
              onPointerMove={(event) => {
                if (event.pointerType === "mouse") setIndex(position);
              }}
              onClick={() => choose(command)}
            >
              <NavigationIcon name={command.icon} />
              <span className="min-w-0">
                <span className="font-semibold">{command.label}</span>
                <span className="mt-0.5 block text-xs text-ink-muted">
                  {command.detail}
                </span>
              </span>
              {command.shortcut && (
                <kbd dir="ltr" aria-hidden="true">
                  {command.shortcut}
                </kbd>
              )}
            </button>
          </li>
        ))}
      </ul>
      <p className="mt-3 hidden border-t border-line pt-3 text-xs text-ink-muted sm:block">
        Use the arrow keys to move, Enter to open or Esc to close.
      </p>
    </Dialog>
  );
}
