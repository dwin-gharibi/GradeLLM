"use client";
import { useState, useEffect } from "react";
import type { ConsolePreferences } from "@/lib/api";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/panels/form";
import { Sketch } from "@/components/grading-scene";

const storageKey = "gradellm:appearance";
const palettes = {
  workspace: "Workspace",
  indigo: "Indigo",
  teal: "Teal",
  blue: "Blue",
  plum: "Plum",
  coral: "Coral",
  amber: "Amber",
};
const choices = {
  accent: palettes,
  density: {
    workspace: "Workspace",
    comfortable: "Comfortable",
    compact: "Compact",
  },
  icons: { tinted: "Tinted", outline: "Outline", bold: "Bold" },
  depth: { flat: "Flat", soft: "Subtle", raised: "Raised" },
  illustrations: {
    full: "Full scenes",
    simple: "One object",
    minimal: "Guide icon",
  },
  motion: { system: "Follow device", reduce: "Reduce motion" },
};
type Preferences = { [K in keyof typeof choices]: keyof (typeof choices)[K] };
const defaults: Preferences = {
  accent: "workspace",
  density: "workspace",
  icons: "outline",
  depth: "flat",
  illustrations: "full",
  motion: "system",
};
const labels = {
  accent: "Accent color",
  density: "Spacing",
  icons: "Navigation icons",
  depth: "Surface shadows",
  illustrations: "Page illustrations",
  motion: "Animation",
};
const keys = Object.keys(choices) as (keyof Preferences)[];

function load(): Preferences {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) ?? "null");
    if (value && typeof value === "object" && !value.illustrations)
      value.illustrations = "full";
    if (value && typeof value === "object" && !value.depth)
      value.depth = defaults.depth;
    if (
      value &&
      keys.every(
        (key) =>
          typeof value[key] === "string" &&
          Object.hasOwn(choices[key], value[key]),
      )
    )
      return value;
  } catch {}
  return defaults;
}
export function useAppearance(workspace?: ConsolePreferences) {
  const [values, set] = useState(defaults);
  const [temporary, setTemporary] = useState(false);
  useEffect(() => {
    set(load());
    const listener = (e: StorageEvent) => {
      if (e.key === storageKey || e.key === null) set(load());
    };
    window.addEventListener("storage", listener);
    return () => window.removeEventListener("storage", listener);
  }, []);
  useEffect(() => {
    const root = document.documentElement.dataset;
    root.accent =
      values.accent === "workspace"
        ? (workspace?.accent ?? "teal")
        : values.accent;
    root.density =
      values.density === "workspace"
        ? (workspace?.density ?? "comfortable")
        : values.density;
    root.icons = values.icons;
    root.depth = values.depth;
    root.motion = values.motion;
    root.illustrations = values.illustrations;
  }, [workspace, values]);
  function change(next: Preferences) {
    set(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      setTemporary(false);
    } catch {
      setTemporary(true);
    }
  }
  return { values, change, temporary };
}

export function Appearance({
  values,
  change,
  temporary,
}: ReturnType<typeof useAppearance>) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener("gradellm:appearance-open", show);
    return () => window.removeEventListener("gradellm:appearance-open", show);
  }, []);
  return (
    <>
      <button
        type="button"
        aria-label="Customize appearance"
        aria-haspopup="dialog"
        title="Customize appearance"
        className="shrink-0 rounded-md p-2 text-ink-muted hover:bg-surface-muted hover:text-accent"
        onClick={() => setOpen(true)}
      >
        <svg
          viewBox="0 0 24 24"
          width="17"
          height="17"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          aria-hidden
        >
          <path d="M12 3a9 9 0 1 0 0 18h1a2 2 0 0 0 1.6-3.2 2 2 0 0 1 1.6-3.2H18c5 0 4-11.6-6-11.6Z" />
          {[
            [7, 12],
            [10, 8],
            [15, 8],
            [18, 11],
          ].map(([x, y]) => (
            <circle
              key={x}
              cx={x}
              cy={y}
              r="1.35"
              stroke="none"
              fill="currentColor"
            />
          ))}
        </svg>
      </button>
      {open && (
        <Dialog
          open
          size="md"
          title="Customize appearance"
          description="Changes apply immediately in this browser across workspaces."
          onClose={() => setOpen(false)}
          footer={
            <>
              <Button onClick={() => change(defaults)}>Reset appearance</Button>
              <Button tone="primary" onClick={() => setOpen(false)}>
                Done
              </Button>
            </>
          }
        >
          <div className="space-y-4">
            <div
              aria-hidden
              className="scene-preview flex items-center justify-center overflow-hidden rounded-xl border border-line bg-surface-sunken"
            >
              <div className="h-28 w-52">
                <Sketch scene="pipeline" />
              </div>
              <div className="hidden h-28 w-52 sm:block">
                <Sketch scene="team" />
              </div>
            </div>
            {keys.map((key) => (
              <fieldset key={key}>
                <legend className="mb-2 text-[13px] font-semibold">
                  {labels[key]}
                </legend>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(choices[key]).map(([value, label]) => (
                    <label
                      key={value}
                      className="relative flex cursor-pointer items-center gap-1.5 rounded-lg border border-line px-2.5 py-2 text-[13px] text-ink-muted has-[:checked]:border-accent/60 has-[:checked]:bg-accent-soft has-[:checked]:text-accent has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2"
                    >
                      <input
                        type="radio"
                        name={"appearance-" + key}
                        className="sr-only"
                        checked={values[key] === value}
                        onChange={() => change({ ...values, [key]: value })}
                      />
                      {key === "accent" && value !== "workspace" && (
                        <span
                          className="swatch size-3 rounded-full"
                          data-swatch={value}
                          aria-hidden
                        />
                      )}
                      {key === "icons" && (
                        <svg
                          viewBox="0 0 20 20"
                          width="16"
                          height="16"
                          aria-hidden
                          stroke="currentColor"
                          strokeLinejoin="round"
                          fill={
                            value === "tinted"
                              ? "rgb(var(--accent-ink) / 25%)"
                              : "none"
                          }
                          strokeWidth={value === "bold" ? 2.5 : 1.6}
                        >
                          <path d="M10 2 2 6v8l8 4 8-4V6ZM2 6l8 4 8-4M10 10v8" />
                        </svg>
                      )}
                      {label}
                    </label>
                  ))}
                </div>
              </fieldset>
            ))}
            {temporary && (
              <p role="status" className="text-sm text-warn">
                Browser storage is unavailable. These settings last until
                reload.
              </p>
            )}
          </div>
        </Dialog>
      )}
    </>
  );
}
