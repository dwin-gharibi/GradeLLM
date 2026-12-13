"use client";

import { useState } from "react";
import { usePathname } from "next/navigation";
import { Check, Eye, EyeOff } from "lucide-react";
import { Sketch, type Scene } from "./grading-scene";
import { usePartHover } from "./illustration-parts";

export type SceneChoice<T extends string = string> = {
  id: T;
  label: string;
  scene: Scene;
  description: string;
  disabled?: boolean;
  ariaLabel?: string;
};

export function SceneExplorer<T extends string>({
  title,
  label,
  items,
  current,
  onSelect,
  stepper = false,
}: {
  title: string;
  label: string;
  items: readonly SceneChoice<T>[];
  current: T;
  onSelect: (id: T) => void;
  stepper?: boolean;
}) {
  const [compact, setCompact] = useState(false);
  const path = usePathname();
  const hover = usePartHover();
  const selected = items.findIndex((item) => item.id === current);
  if (!items.length) return null;
  return (
    <section className="panel result-path">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-4 pt-3">
        <h2 className="text-base font-semibold tracking-tight">{title}</h2>
        <button
          type="button"
          className="inline-flex items-center gap-1 px-1 py-2 text-xs text-ink-muted hover:text-accent"
          onClick={() => setCompact(!compact)}
        >
          {compact ? (
            <Eye size={15} aria-hidden />
          ) : (
            <EyeOff size={15} aria-hidden />
          )}
          {compact ? "Show illustrations" : "Compact view"}
        </button>
      </div>
      <nav
        aria-label={label}
        className={compact ? "flow-links condensed" : "flow-links"}
      >
        {items.map(({ id, scene, label: name, ariaLabel, disabled }, index) => (
          <button
            key={id}
            type="button"
            {...hover}
            className="scene-launcher"
            aria-current={
              id === current ? (stepper ? "step" : "page") : undefined
            }
            aria-label={ariaLabel}
            disabled={disabled}
            onClick={() => onSelect(id)}
          >
            {!compact && (
              <Sketch
                scene={
                  path === "/settings/gateway"
                    ? ((
                        {
                          overview: "gateway",
                          models: "panel",
                          ledger: "audit",
                        } as Record<string, Scene>
                      )[id] ?? scene)
                    : scene
                }
              />
            )}
            <span>
              {stepper && index < selected && (
                <Check
                  className="me-1 inline align-text-bottom"
                  size={14}
                  aria-hidden
                />
              )}
              {name}
            </span>
          </button>
        ))}
      </nav>
      {selected >= 0 && (
        <p
          className="animate-rise border-t border-line px-4 py-2.5 text-[13px] text-ink-muted"
          aria-live="polite"
        >
          {items[selected].description}
        </p>
      )}
    </section>
  );
}
