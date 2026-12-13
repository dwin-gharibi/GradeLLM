"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/icon";
import type { Me } from "@/lib/api";

type Choice = "pinned" | "hidden";
type Preferences = Record<string, Choice>;

function read(key: string): Preferences {
  try {
    const entries: unknown = JSON.parse(localStorage.getItem(key) ?? "{}");
    if (entries && typeof entries === "object" && !Array.isArray(entries)) {
      return Object.fromEntries(
        Object.entries(entries).filter(
          ([, v]) => v === "hidden" || v === "pinned",
        ),
      );
    }
  } catch {}
  return {};
}

export function useLibrary(me?: Me) {
  const key = me?.active_tenant
    ? "gradellm:library:" + JSON.stringify([me.kind, me.name, me.active_tenant])
    : null;
  const [state, setState] = useState<{
    key: string | null;
    values: Preferences;
  }>({ key: null, values: {} });
  const [temporary, setTemporary] = useState(false);
  useEffect(() => {
    if (!key) return;
    function load() {
      if (key) setState({ key, values: read(key) });
    }
    load();
    const receive = (event: StorageEvent) => {
      if (event.key === key || event.key === null) load();
    };
    window.addEventListener("storage", receive);
    return () => window.removeEventListener("storage", receive);
  }, [key]);
  const values = state.key === key ? state.values : {};
  function change(name: string, value?: Choice) {
    if (!key) return;
    const next = { ...values };
    if (value) next[name] = value;
    else delete next[name];
    setState({ key, values: next });
    try {
      localStorage.setItem(key, JSON.stringify(next));
      setTemporary(false);
    } catch {
      setTemporary(true);
    }
  }
  function visible<T>(items: T[], id: (item: T) => string) {
    const shown = items.filter((item) => values[id(item)] !== "hidden");
    return shown.sort(
      (a, b) =>
        Number(values[id(b)] === "pinned") - Number(values[id(a)] === "pinned"),
    );
  }
  function buttons(name: string, title: string, onHide?: () => void) {
    if (!key) return null;
    const pinned = values[name] === "pinned";
    return (
      <div className="flex gap-1 text-xs">
        <button
          type="button"
          className="inline-flex min-h-8 items-center gap-1 rounded-md px-2 text-accent hover:bg-accent-soft aria-pressed:bg-accent-soft"
          aria-pressed={pinned}
          aria-label={"Pin " + title}
          onClick={() => change(name, pinned ? undefined : "pinned")}
        >
          <Icon name="pin" size={15} />
          {pinned ? "Pinned" : "Pin"}
        </button>
        <button
          className="inline-flex min-h-8 items-center gap-1 rounded-md px-2 text-ink-muted hover:bg-surface-muted hover:text-ink"
          type="button"
          aria-label={"Hide " + title + " from my library"}
          onClick={() => {
            change(name, "hidden");
            onHide?.();
          }}
        >
          <Icon name="eye-off" size={15} /> Hide
        </button>
      </div>
    );
  }
  function restore(items: { id: string; title: string }[]) {
    const hidden = items.filter((i) => values[i.id] === "hidden");
    return (
      <>
        {temporary && (
          <p role="status" className="text-xs text-warn">
            Browser storage is unavailable. Changes last until you leave this
            page.
          </p>
        )}
        {hidden.length > 0 && (
          <details className="rounded-lg border border-line bg-surface px-4 py-3 text-[13px]">
            <summary className="cursor-pointer font-medium">
              Hidden in my library ({hidden.length})
            </summary>
            <p className="my-2 text-xs text-ink-muted">
              Hidden in this browser for this workspace. Reviewer access stays
              the same.
            </p>
            <ul className="max-h-56 divide-y divide-line overflow-auto">
              {hidden.map(({ id, title }) => (
                <li
                  className="flex flex-wrap items-center justify-between gap-2 py-1"
                  key={id}
                >
                  <span>{title}</span>
                  <button
                    type="button"
                    className="rounded-md p-2 text-accent hover:bg-accent-soft"
                    aria-label={"Restore " + title}
                    onClick={() => change(id)}
                  >
                    <Icon name="undo" className="me-1 inline" size={14} />{" "}
                    Restore
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
      </>
    );
  }
  return {
    visible,
    buttons,
    restore,
    pinned: (id: string) => values[id] === "pinned",
  };
}
