"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import clsx from "clsx";
import { SITE_ONLY } from "@/lib/site-mode";

export type Theme = "light" | "dark" | "system";

const STORAGE_KEY = "gradellm:theme";
const ThemeContext = createContext<{
  theme: Theme;
  resolved: "light" | "dark";
  setTheme: (theme: Theme) => void;
}>({ theme: "light", resolved: "light", setTheme: () => {} });

function systemTheme(): "light" | "dark" {
  if (typeof window === "undefined") return "dark";
  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

function apply(theme: Theme): "light" | "dark" {
  const resolved = theme === "system" ? systemTheme() : theme;
  document.documentElement.dataset.theme = resolved;
  return resolved;
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<Theme>("light");
  const [resolved, setResolved] = useState<"light" | "dark">("light");

  useEffect(() => {
    let stored: Theme = "light";
    try {
      stored = (localStorage.getItem(STORAGE_KEY) as Theme) || "light";
    } catch {}
    setThemeState(stored);
    setResolved(apply(stored));
  }, []);

  useEffect(() => {
    if (theme !== "system") return;
    const query = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = () => setResolved(apply("system"));
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, [theme]);

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next);
    setResolved(apply(next));
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch {}
  }, []);

  return (
    <ThemeContext.Provider value={{ theme, resolved, setTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

export const useTheme = () => useContext(ThemeContext);

const OPTIONS: { value: Theme; label: string; glyph: string }[] = [
  {
    value: "light",
    label: "Light",
    glyph:
      "M15 10a5 5 0 1 0 0 .01M10 1v2m0 14v2M1 10h2m14 0h2M4 4l1 1m10 10 1 1M4 16l1-1M15 5l1-1",
  },
  {
    value: "dark",
    label: "Dark",
    glyph: "M17 12a7.5 7.5 0 1 1-9-9 7.3 7.3 0 0 0 9 9Z",
  },
  {
    value: "system",
    label: "System",
    glyph: "M3 3h14a1 1 0 0 1 1 1v9H2V4a1 1 0 0 1 1-1Zm7 10v4m-4 0h8",
  },
];

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  return (
    <div
      className="flex items-center gap-0.5 rounded-md border border-line bg-surface-sunken p-0.5"
      role="radiogroup"
      aria-label="Colour theme"
    >
      {OPTIONS.map((option, index) => (
        <button
          key={option.value}
          type="button"
          role="radio"
          tabIndex={theme === option.value ? 0 : -1}
          onKeyDown={(event) => {
            if (
              !["ArrowRight", "ArrowDown", "ArrowLeft", "ArrowUp"].includes(
                event.key,
              )
            )
              return;
            const step = ["ArrowRight", "ArrowDown"].includes(event.key)
              ? 1
              : -1;
            event.preventDefault();
            const next = (index + step + OPTIONS.length) % OPTIONS.length;
            setTheme(OPTIONS[next].value);
            event.currentTarget.parentElement
              ?.querySelectorAll("button")
              [next]?.focus();
          }}
          aria-checked={theme === option.value}
          aria-label={option.label}
          title={option.label}
          onClick={() => setTheme(option.value)}
          className={clsx(
            "grid h-7 w-7 place-items-center rounded-[6px] transition-colors duration-150",
            theme === option.value
              ? "bg-accent-soft text-accent shadow-elevate"
              : "text-ink-faint hover:text-ink-muted",
          )}
        >
          <svg
            aria-hidden="true"
            width="16"
            height="16"
            viewBox="0 0 20 20"
            stroke="currentColor"
            strokeWidth="1.6"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d={option.glyph} />
          </svg>
        </button>
      ))}
    </div>
  );
}

export function ThemeScript({ nonce }: { nonce?: string }) {
  const dashboard = SITE_ONLY
    ? ""
    : 'if(location.pathname==="/"&&localStorage.getItem("gradellm.token"))document.documentElement.dataset.openingDashboard="";';
  const script = `(function(){try{var t=localStorage.getItem("${STORAGE_KEY}")||"light";var d=t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);document.documentElement.dataset.theme=d?"dark":"light";${dashboard}}catch(e){}})();`;
  return (
    <script
      suppressHydrationWarning
      nonce={nonce}
      dangerouslySetInnerHTML={{ __html: script }}
    />
  );
}
