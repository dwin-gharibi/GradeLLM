"use client";

import clsx from "clsx";
import { createPortal } from "react-dom";
import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

export interface MenuItem {
  id: string;
  label: string;
  hint?: string;
  tone?: "default" | "danger";
  disabled?: boolean;
  disabledReason?: string;
  run: () => void;
}

export function Menu({
  items,
  label = "Actions",
  align = "end",
  trigger,
}: {
  items: MenuItem[];
  label?: string;
  align?: "start" | "end";
  trigger?: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [mounted, setMounted] = useState(false);
  const [at, setAt] = useState<{ top: number; left: number; right: number }>({
    top: 0,
    left: 0,
    right: 0,
  });
  const root = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const menuId = useId();

  useEffect(() => setMounted(true), []);

  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const trigger = triggerRef.current?.getBoundingClientRect();
      if (!trigger) return;
      const height = listRef.current?.offsetHeight ?? 0;
      const below = window.innerHeight - trigger.bottom;
      const flip = height > 0 && below < height + 8 && trigger.top > below;
      setAt({
        top: flip ? trigger.top - height - 4 : trigger.bottom + 4,
        left: trigger.left,
        right: window.innerWidth - trigger.right,
      });
    };
    place();
    const frame = requestAnimationFrame(place);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
    };
  }, [open]);

  const close = useCallback((returnFocus = true) => {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      const target = event.target as Node;
      if (root.current?.contains(target) || listRef.current?.contains(target)) {
        return;
      }
      close(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open, close]);

  const enabled = items.filter((item) => !item.disabled);

  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);
  useEffect(() => {
    if (open) itemRefs.current[active]?.focus();
  }, [open, active]);

  const move = (delta: number) => {
    if (enabled.length === 0) return;
    setActive((current) => {
      const order = items
        .map((item, index) => (item.disabled ? -1 : index))
        .filter((i) => i >= 0);
      const at = order.indexOf(current);
      const next = order[(at + delta + order.length) % order.length];
      return next ?? order[0];
    });
  };

  return (
    <div ref={root} className="relative">
      <button
        ref={triggerRef}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={trigger ? undefined : label}
        onClick={() => {
          setOpen((value) => !value);
          setActive(items.findIndex((item) => !item.disabled));
        }}
        onKeyDown={(event) => {
          if (
            event.key === "ArrowDown" ||
            event.key === "Enter" ||
            event.key === " "
          ) {
            if (!open) {
              event.preventDefault();
              setOpen(true);
              setActive(items.findIndex((item) => !item.disabled));
            }
          }
        }}
        className={clsx(
          "inline-flex min-h-8 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[13px] transition-colors",
          open
            ? "border-line-strong bg-surface-muted text-ink"
            : "border-line text-ink-muted hover:border-line-strong hover:text-ink",
        )}
      >
        {trigger ?? (
          <svg
            viewBox="0 0 24 24"
            className="h-3.5 w-3.5"
            fill="currentColor"
            aria-hidden
          >
            <circle cx="12" cy="5" r="1.6" />
            <circle cx="12" cy="12" r="1.6" />
            <circle cx="12" cy="19" r="1.6" />
          </svg>
        )}
      </button>

      {open &&
        mounted &&
        createPortal(
          <div
            ref={listRef}
            id={menuId}
            role="menu"
            aria-label={label}
            tabIndex={-1}
            onKeyDown={(event) => {
              if (event.key === "Escape") {
                event.stopPropagation();
                close();
              } else if (event.key === "ArrowDown") {
                event.preventDefault();
                move(1);
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                move(-1);
              } else if (event.key === "Home") {
                event.preventDefault();
                setActive(items.findIndex((item) => !item.disabled));
              } else if (event.key === "End") {
                event.preventDefault();
                setActive(items.map((i) => !i.disabled).lastIndexOf(true));
              } else if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                const item = items[active];
                if (item && !item.disabled) {
                  close();
                  item.run();
                }
              }
            }}
            style={
              align === "end"
                ? { top: at.top, right: at.right }
                : { top: at.top, left: at.left }
            }
            className="animate-rise fixed z-[70] min-w-[13rem] max-w-[calc(100vw-1.5rem)] rounded-xl border border-line-strong bg-surface p-1 shadow-elevate-lg"
          >
            {items.map((item, index) => (
              <button
                key={item.id}
                type="button"
                role="menuitem"
                disabled={item.disabled}
                title={item.disabled ? item.disabledReason : undefined}
                tabIndex={index === active ? 0 : -1}
                ref={(node) => {
                  itemRefs.current[index] = node;
                }}
                onMouseEnter={() => !item.disabled && setActive(index)}
                onClick={() => {
                  close();
                  item.run();
                }}
                className={clsx(
                  "flex w-full flex-col items-start gap-1 rounded-lg px-3 py-2 text-start text-[13px] transition-colors",
                  item.disabled && "cursor-not-allowed opacity-45",
                  !item.disabled && index === active && "bg-surface-muted",
                  item.tone === "danger" ? "text-bad" : "text-ink",
                )}
              >
                {item.label}
                {(item.hint || (item.disabled && item.disabledReason)) && (
                  <span className="text-[11.5px] font-normal leading-snug text-ink-faint">
                    {item.disabled ? item.disabledReason : item.hint}
                  </span>
                )}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </div>
  );
}
