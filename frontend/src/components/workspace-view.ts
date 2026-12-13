"use client";

import { useState, useEffect } from "react";
import type { Me } from "@/lib/api";

export function useWorkspaceView<T>(
  me: Me | undefined,
  section: string,
  initial: T,
  parse: (value: unknown) => T,
) {
  const key =
    me &&
    JSON.stringify([
      "gradellm.view",
      me.kind,
      me.active_tenant,
      me.name,
      section,
    ]);
  const [entry, setEntry] = useState<{
    key?: string;
    value: T;
    temporary: boolean;
  }>();
  useEffect(() => {
    if (!key) return;
    function restore() {
      try {
        setEntry({
          key,
          value: parse(JSON.parse(localStorage.getItem(key!) ?? "null")),
          temporary: false,
        });
      } catch {
        setEntry({ key, value: initial, temporary: true });
      }
    }
    restore();
    function changed(e: StorageEvent) {
      if (e.key === key || e.key === null) restore();
    }
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, [key, initial, parse]);
  function save(value: T) {
    if (!key) return;
    let temporary = false;
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      temporary = true;
    }
    setEntry({ key, value, temporary });
  }
  return {
    value: entry && entry.key === key ? entry.value : initial,
    save,
    temporary: !!entry?.temporary,
    ready: !!key && entry?.key === key,
  };
}
