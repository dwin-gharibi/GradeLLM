"use client";

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { Dialog } from "@/components/ui/dialog";

export interface Shortcut {
  keys: string;
  label: string;
  group: string;
  run: () => void;
}

const ShortcutContext = createContext<{
  register: (shortcut: Shortcut) => () => void;
  openHelp: () => void;
}>({ register: () => () => {}, openHelp: () => {} });

function globalShortcuts(router: ReturnType<typeof useRouter>): Shortcut[] {
  const go = (path: string, label: string, keys: string): Shortcut => ({
    keys,
    label,
    group: "Go to",
    run: () => router.push(path),
  });
  return [
    go("/", "Dashboard", "g d"),
    go("/runs", "Runs", "g r"),
    go("/review", "Review queue", "g q"),
    go("/queue", "Queue and operations", "g o"),
    go("/submissions", "Submissions", "g u"),
    go("/learners", "Learners", "g l"),
    go("/evidence", "Evidence explorer", "g e"),
    go("/judges", "Judges", "g j"),
    go("/search", "Search", "g s"),
    go("/exports", "Exports", "g x"),
    go("/settings/gateway", "Model gateway", "g m"),
    go("/settings/configuration", "Configuration", "g c"),
    go("/integrations", "Integrations", "g i"),
    go("/settings", "Settings", "g ,"),
  ];
}

function isTyping(target: EventTarget | null): boolean {
  const node = target as HTMLElement | null;
  if (!node) return false;
  const tag = node.tagName;
  return (
    tag === "INPUT" ||
    tag === "TEXTAREA" ||
    tag === "SELECT" ||
    node.isContentEditable === true
  );
}

export function ShortcutProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [help, setHelp] = useState(false);
  const registered = useRef(new Map<string, Shortcut>());
  const pending = useRef<{ prefix: string; at: number } | null>(null);

  const register = useCallback((shortcut: Shortcut) => {
    registered.current.set(shortcut.keys, shortcut);
    return () => {
      registered.current.delete(shortcut.keys);
    };
  }, []);

  const globals = useMemo(() => globalShortcuts(router), [router]);

  useEffect(() => {
    const unregister = globals.map(register);
    return () => unregister.forEach((undo) => undo());
  }, [globals, register]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (isTyping(event.target)) return;

      const key = event.key === "?" ? "?" : event.key.toLowerCase();

      if (key === "?") {
        event.preventDefault();
        setHelp(true);
        return;
      }

      const now = Date.now();
      if (pending.current && now - pending.current.at > 1200)
        pending.current = null;

      if (pending.current) {
        const combined = `${pending.current.prefix} ${key}`;
        pending.current = null;
        const match = registered.current.get(combined);
        if (match) {
          event.preventDefault();
          match.run();
        }
        return;
      }

      const isPrefix = [...registered.current.keys()].some((keys) =>
        keys.startsWith(`${key} `),
      );
      if (isPrefix) {
        pending.current = { prefix: key, at: now };
        return;
      }

      const match = registered.current.get(key);
      if (match) {
        event.preventDefault();
        match.run();
      }
    };

    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const value = useMemo(
    () => ({ register, openHelp: () => setHelp(true) }),
    [register],
  );

  return (
    <ShortcutContext.Provider value={value}>
      {children}
      <ShortcutHelp
        open={help}
        onClose={() => setHelp(false)}
        shortcuts={[...registered.current.values()]}
      />
    </ShortcutContext.Provider>
  );
}

export function useShortcuts(shortcuts: Shortcut[]) {
  const { register } = useContext(ShortcutContext);
  const signature = shortcuts.map((item) => item.keys).join("|");
  const latest = useRef(shortcuts);
  latest.current = shortcuts;

  useEffect(() => {
    const undo = latest.current.map((shortcut) =>
      register({
        ...shortcut,
        run: () =>
          latest.current.find((item) => item.keys === shortcut.keys)?.run(),
      }),
    );
    return () => undo.forEach((remove) => remove());
  }, [signature, register]);
}

export function useShortcutHelp() {
  return useContext(ShortcutContext).openHelp;
}

function ShortcutHelp({
  open,
  onClose,
  shortcuts,
}: {
  open: boolean;
  onClose: () => void;
  shortcuts: Shortcut[];
}) {
  const groups = new Map<string, Shortcut[]>();
  for (const shortcut of shortcuts) {
    const list = groups.get(shortcut.group) ?? [];
    list.push(shortcut);
    groups.set(shortcut.group, list);
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Keyboard shortcuts"
      description="Shortcuts never fire while you are typing, and never act without confirming first."
      size="lg"
    >
      <div className="grid gap-6 sm:grid-cols-2">
        {[...groups.entries()].map(([group, items]) => (
          <div key={group}>
            <p className="label pb-2">{group}</p>
            <ul className="space-y-1">
              {items.map((item) => (
                <li
                  key={item.keys}
                  className="flex items-center justify-between gap-4 text-[13px]"
                >
                  <span className="text-ink-muted">{item.label}</span>
                  <span className="flex shrink-0 gap-1">
                    {item.keys.split(" ").map((key, index) => (
                      <kbd
                        key={`${key}-${index}`}
                        className="rounded border border-line bg-surface-sunken px-1.5 py-0.5 font-mono text-[10.5px] text-ink"
                      >
                        {key}
                      </kbd>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Dialog>
  );
}
