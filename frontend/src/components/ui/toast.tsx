"use client";

import clsx from "clsx";
import {
  ChevronDown,
  ChevronUp,
  CircleAlert,
  CircleCheck,
  Info,
  LoaderCircle,
  Undo2,
  X,
} from "lucide-react";
import styles from "./feedback.module.css";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type ToastTone = "success" | "error" | "info";

export interface Toast {
  id: number;
  tone: ToastTone;
  title: string;
  body?: string;
  undo?: { label: string; run: () => void | Promise<void> };
  duration?: number;
}

type ToastInput = Omit<Toast, "id">;

const ToastContext = createContext<{
  push: (toast: ToastInput) => number;
  dismiss: (id: number) => void;
}>({ push: () => 0, dismiss: () => {} });

const DEFAULT_DURATION = 5_000;
const VISIBLE_COUNT = 3;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);
  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);
  const push = useCallback((toast: ToastInput) => {
    const id = nextId.current++;
    setToasts((current) => [...current, { ...toast, id }]);
    return id;
  }, []);
  const value = useMemo(() => ({ push, dismiss }), [push, dismiss]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      {toasts.length > 0 && <ToastQueue toasts={toasts} dismiss={dismiss} />}
    </ToastContext.Provider>
  );
}

function ToastQueue({
  toasts,
  dismiss,
}: {
  toasts: Toast[];
  dismiss: (id: number) => void;
}) {
  const list = useRef<HTMLDivElement>(null);
  const previous = useRef<HTMLElement | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [away, setAway] = useState(false);
  const extra = toasts.length - VISIBLE_COUNT;
  const showAll = expanded && extra > 0;
  const visible = showAll ? toasts : toasts.slice(0, VISIBLE_COUNT);
  const queueId = useId();

  useEffect(() => {
    if (extra <= 0) setExpanded(false);
  }, [extra]);

  useEffect(() => {
    function visibility() {
      setAway(document.hidden);
    }
    function blur() {
      setAway(true);
    }
    function shortcut(event: KeyboardEvent) {
      if (
        event.key !== "F8" ||
        event.defaultPrevented ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey
      )
        return;
      if (!list.current || document.querySelector('[aria-modal="true"]'))
        return;
      event.preventDefault();
      if (list.current.contains(document.activeElement)) {
        previous.current?.focus();
        return;
      }
      previous.current = document.activeElement as HTMLElement;
      list.current.querySelector<HTMLElement>("button:not(:disabled)")?.focus();
    }
    visibility();
    window.addEventListener("blur", blur);
    window.addEventListener("focus", visibility);
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("keydown", shortcut);
    return () => {
      window.removeEventListener("blur", blur);
      window.removeEventListener("focus", visibility);
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("keydown", shortcut);
    };
  }, []);

  const remove = useCallback(
    (id: number) => {
      const active = document.activeElement;
      if (
        active?.closest("[data-toast-id]")?.getAttribute("data-toast-id") ===
        String(id)
      ) {
        const next = list.current?.querySelector<HTMLElement>(
          '[data-toast-id]:not([data-toast-id="' +
            id +
            '"]) button:not(:disabled)',
        );
        (next ?? previous.current)?.focus({ preventScroll: true });
      }
      dismiss(id);
    },
    [dismiss],
  );

  return (
    <section
      aria-label="Notifications"
      aria-keyshortcuts="F8"
      className={clsx(
        styles.queue,
        "pointer-events-none fixed z-[80] flex flex-col items-stretch gap-2",
      )}
    >
      {extra > 0 && (
        <button
          type="button"
          aria-expanded={showAll}
          aria-controls={queueId}
          onClick={() => setExpanded(!showAll)}
          className="pointer-events-auto inline-flex min-h-8 items-center gap-1.5 self-end rounded-md border border-line-strong bg-surface px-2.5 text-xs font-medium text-ink hover:bg-surface-muted"
        >
          {showAll ? (
            <>
              <ChevronDown size={14} aria-hidden /> Show fewer
            </>
          ) : (
            <>
              <ChevronUp size={14} aria-hidden /> {extra} more{" "}
              {extra === 1 ? "notification" : "notifications"}
            </>
          )}
        </button>
      )}
      <div
        ref={list}
        id={queueId}
        className={clsx(
          "flex min-h-0 flex-col gap-2",
          showAll && "pointer-events-auto overflow-y-auto overscroll-contain",
        )}
      >
        {visible.map((toast) => (
          <ToastCard
            key={toast.id}
            toast={toast}
            dismiss={remove}
            hold={away || showAll}
          />
        ))}
      </div>
    </section>
  );
}

export function useToast() {
  const { push, dismiss } = useContext(ToastContext);
  return useMemo(
    () => ({
      dismiss,
      success: (title: string, rest: Partial<ToastInput> = {}) =>
        push({ tone: "success", title, ...rest }),
      info: (title: string, rest: Partial<ToastInput> = {}) =>
        push({ tone: "info", title, ...rest }),
      error: (title: string, error?: unknown, rest: Partial<ToastInput> = {}) =>
        push({
          tone: "error",
          title,
          body: describe(error),
          duration: Infinity,
          ...rest,
        }),
      push,
    }),
    [push, dismiss],
  );
}

function describe(error: unknown): string | undefined {
  if (error == null) return;
  if (error instanceof Error) return error.message;
  if (typeof error === "object") {
    const { detail, message } = error as {
      detail?: unknown;
      message?: unknown;
    };
    if (typeof detail === "string") return detail;
    if (typeof message === "string") return message;
    return;
  }
  return String(error);
}

const TONES = {
  success: { icon: CircleCheck, color: "text-ok", background: "bg-ok-soft" },
  error: { icon: CircleAlert, color: "text-bad", background: "bg-bad-soft" },
  info: { icon: Info, color: "text-accent", background: "bg-accent-soft" },
};

function ToastCard({
  toast,
  dismiss,
  hold,
}: {
  toast: Toast;
  dismiss: (id: number) => void;
  hold: boolean;
}) {
  const card = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const bodyId = useId();
  const [undoing, setUndoing] = useState(false);
  const [failure, setFailure] = useState("");
  const [focused, setFocused] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const tone = failure ? "error" : toast.tone;
  const { icon: Glyph, color, background } = TONES[tone];
  const duration =
    toast.duration ??
    (tone === "error" ? Infinity : toast.undo ? 10_000 : DEFAULT_DURATION);
  const remaining = useRef(duration);
  const timed = Number.isFinite(duration) && !failure;
  const paused = hold || focused || hovered || expanded || undoing;
  const title = failure ? "Couldn’t undo this change" : toast.title;
  const body = failure || toast.body;
  const long = body && (body.length > 160 || body.split("\n").length > 3);

  useEffect(() => {
    if (!timed) return;
    const track = (event: PointerEvent) => {
      if (event.pointerType === "touch") return;
      const bounds = card.current?.getBoundingClientRect();
      if (bounds)
        setHovered(
          event.clientX >= bounds.left &&
            event.clientX <= bounds.right &&
            event.clientY >= bounds.top &&
            event.clientY <= bounds.bottom,
        );
    };
    const leave = () => setHovered(false);
    document.addEventListener("pointermove", track, { passive: true });
    document.addEventListener("pointerleave", leave);
    return () => {
      document.removeEventListener("pointermove", track);
      document.removeEventListener("pointerleave", leave);
    };
  }, [timed]);

  useEffect(() => {
    if (!timed || paused) return;
    const start = Date.now();
    const timer = window.setTimeout(() => dismiss(toast.id), remaining.current);
    return () => {
      clearTimeout(timer);
      remaining.current = Math.max(0, remaining.current - (Date.now() - start));
    };
  }, [paused, timed, dismiss, toast.id]);

  async function undo() {
    if (!toast.undo || undoing) return;
    setUndoing(true);
    try {
      await toast.undo.run();
      dismiss(toast.id);
    } catch (error) {
      setFailure(
        describe(error) || "The change is still in place. Please try again.",
      );
    } finally {
      setUndoing(false);
    }
  }

  return (
    <div
      ref={card}
      role={tone === "error" ? "alert" : "status"}
      aria-atomic="true"
      data-toast-id={toast.id}
      onFocus={() => setFocused(true)}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget))
          setFocused(false);
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          if (!undoing) dismiss(toast.id);
        }
      }}
      className={clsx(
        styles.toast,
        "pointer-events-none relative flex shrink-0 items-start gap-3 rounded-lg border border-line-strong bg-surface p-3 text-ink [overflow-wrap:anywhere]",
      )}
    >
      <span
        className={clsx(
          "grid size-8 shrink-0 place-items-center rounded-full",
          color,
          background,
        )}
      >
        <Glyph size={18} strokeWidth={2} aria-hidden />
      </span>
      <div className="min-w-0 flex-1 self-center">
        <p
          id={titleId}
          className="text-sm font-semibold leading-5 tracking-tight"
        >
          {title}
        </p>
        {body && body !== title && (
          <p
            id={bodyId}
            className={clsx(
              "mt-1 whitespace-pre-line text-[13px] leading-5 text-ink-muted",
              long && !expanded && "line-clamp-3",
              expanded &&
                "pointer-events-auto max-h-[22dvh] select-text overflow-auto overscroll-contain",
            )}
          >
            {body}
          </p>
        )}
        {((long && body !== title) || toast.undo) && (
          <div className="mt-1.5 flex flex-wrap items-center gap-3">
            {long && body !== title && (
              <button
                type="button"
                aria-expanded={expanded}
                aria-controls={bodyId}
                onClick={() => setExpanded(!expanded)}
                className="pointer-events-auto inline-flex min-h-7 items-center gap-1 text-xs font-medium text-ink-muted hover:text-ink"
              >
                {expanded ? "Hide details" : "Show details"}{" "}
                <ChevronDown
                  aria-hidden
                  size={13}
                  className={expanded ? "rotate-180" : ""}
                />
              </button>
            )}
            {toast.undo && (
              <button
                type="button"
                aria-describedby={titleId}
                aria-disabled={undoing}
                onClick={() => void undo()}
                className="pointer-events-auto inline-flex min-h-7 items-center gap-1.5 text-[13px] font-semibold text-accent underline-offset-2 hover:underline aria-disabled:opacity-70"
              >
                {undoing ? (
                  <LoaderCircle
                    aria-hidden
                    size={14}
                    className="motion-safe:animate-spin"
                  />
                ) : (
                  <Undo2 aria-hidden size={14} />
                )}
                {undoing ? "Undoing…" : toast.undo.label}
              </button>
            )}
          </div>
        )}
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        aria-describedby={titleId}
        disabled={undoing}
        onClick={() => dismiss(toast.id)}
        className="pointer-events-auto grid size-8 shrink-0 place-items-center rounded-md text-ink-muted transition-colors hover:bg-surface-muted hover:text-ink disabled:opacity-50"
      >
        <X size={16} aria-hidden />
      </button>
      {timed && (
        <span
          aria-hidden
          className={clsx(styles.timer, color)}
          style={{
            animationDuration: duration + "ms",
            animationPlayState: paused ? "paused" : "running",
          }}
        />
      )}
    </div>
  );
}
