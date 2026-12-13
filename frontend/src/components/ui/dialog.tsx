"use client";

import clsx from "clsx";
import {
  Check,
  CircleHelp,
  LoaderCircle,
  TriangleAlert,
  X,
} from "lucide-react";
import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import styles from "./feedback.module.css";

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  variant?: "dialog" | "sheet";
  size?: "sm" | "md" | "lg";
  dismissable?: boolean;
  closeOnBackdrop?: boolean;
}

const FOCUSABLE =
  'a[href],button,textarea,input:not([type="hidden"]),select,summary,[contenteditable="true"],[tabindex]';

function controls(root: HTMLElement | null) {
  if (!root) return [];
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (node) => {
      if (
        node.tabIndex < 0 ||
        node.matches(":disabled") ||
        node.closest("[inert],[hidden],[aria-hidden=true]")
      )
        return false;
      const collapsed = node.closest("details:not([open])");
      if (collapsed && !collapsed.querySelector("summary")?.contains(node))
        return false;
      const css = window.getComputedStyle(node);
      return css.display !== "none" && css.visibility !== "hidden";
    },
  );
}

const layers: HTMLElement[] = [];
let restoreScroll: (() => void) | undefined;

function enter(panel: HTMLElement) {
  const trigger =
    document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null;
  if (layers.length === 0) {
    const { body } = document;
    const { overflow, paddingInlineEnd } = body.style;
    const gap = window.innerWidth - document.documentElement.clientWidth;
    if (gap > 0 && gap <= 32) {
      const existing =
        Number.parseFloat(window.getComputedStyle(body).paddingInlineEnd) || 0;
      body.style.paddingInlineEnd = existing + gap + "px";
    }
    body.style.overflow = "hidden";
    restoreScroll = () => {
      body.style.overflow = overflow;
      body.style.paddingInlineEnd = paddingInlineEnd;
    };
  }
  layers.at(-1)?.setAttribute("inert", "");
  layers.push(panel);
  const first =
    controls(panel.querySelector("[data-dialog-body]"))[0] ??
    controls(panel.querySelector("[data-dialog-footer]"))[0] ??
    controls(panel)[0] ??
    panel;
  first.focus({ preventScroll: true });

  return () => {
    const top = layers.at(-1) === panel;
    layers.splice(layers.indexOf(panel), 1);
    if (!layers.length) {
      restoreScroll?.();
      restoreScroll = undefined;
    }
    if (!top) return;
    const parent = layers.at(-1);
    parent?.removeAttribute("inert");
    if (trigger?.isConnected && (!parent || parent.contains(trigger)))
      trigger.focus({ preventScroll: true });
    else parent?.focus({ preventScroll: true });
  };
}

type FrameProps = DialogProps & { prompt?: "primary" | "danger" };

export function Dialog(props: DialogProps) {
  return <DialogFrame {...props} />;
}

function DialogFrame(props: FrameProps) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  if (!props.open || !mounted) return null;
  return createPortal(<Panel {...props} />, document.body);
}

function Panel({
  onClose,
  title,
  description,
  children,
  footer,
  variant = "dialog",
  size = "md",
  dismissable = true,
  closeOnBackdrop = true,
  prompt,
}: FrameProps) {
  const panel = useRef<HTMLDivElement>(null);
  const startedOutside = useRef(false);
  const titleId = useId();
  const descriptionId = useId();
  const sheet = variant === "sheet";
  const Symbol = prompt === "danger" ? TriangleAlert : CircleHelp;

  useLayoutEffect(() => enter(panel.current!), []);

  useEffect(() => {
    function keyDown(event: KeyboardEvent) {
      const root = panel.current;
      if (
        !root ||
        layers.at(-1) !== root ||
        event.defaultPrevented ||
        event.isComposing
      )
        return;
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        if (dismissable && !event.repeat) onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const targets = controls(root);
      const active = document.activeElement;
      if (
        !targets.length ||
        !root.contains(active) ||
        active === root ||
        (event.shiftKey ? active === targets[0] : active === targets.at(-1))
      ) {
        event.preventDefault();
        ((event.shiftKey ? targets.at(-1) : targets[0]) ?? root).focus();
      }
    }
    document.addEventListener("keydown", keyDown);
    return () => document.removeEventListener("keydown", keyDown);
  }, [dismissable, onClose]);

  return (
    <div
      className={clsx(
        "fixed inset-0 z-[60] flex",
        sheet ? "justify-end" : "items-center justify-center p-3 sm:p-6",
      )}
    >
      <div
        aria-hidden
        className={clsx(styles.scrim, "absolute inset-0")}
        onPointerDown={(event) => {
          startedOutside.current =
            dismissable && closeOnBackdrop && event.button === 0;
        }}
        onPointerCancel={() => {
          startedOutside.current = false;
        }}
        onClick={() => {
          if (
            startedOutside.current &&
            dismissable &&
            closeOnBackdrop &&
            layers.at(-1) === panel.current
          )
            onClose();
          startedOutside.current = false;
        }}
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
        className={clsx(
          styles.panel,
          "relative flex max-h-full min-w-0 w-full flex-col overflow-hidden border border-line bg-surface text-ink outline-none [overflow-wrap:anywhere]",
          sheet ? styles.sheet : styles.dialog,
          sheet ? "h-full border-y-0 border-e-0" : "rounded-xl",
          size === "sm" && "max-w-[26rem]",
          size === "md" && (sheet ? "max-w-[34rem]" : "max-w-lg"),
          size === "lg" && (sheet ? "max-w-[42rem]" : "max-w-3xl"),
          prompt && styles.prompt,
        )}
      >
        <header
          className={clsx(
            "flex shrink-0 items-start gap-3 px-4 py-4 sm:px-5",
            !prompt && "border-b border-line",
          )}
        >
          {prompt && (
            <span
              className={clsx(
                "grid size-9 shrink-0 place-items-center rounded-full",
                prompt === "danger"
                  ? "bg-bad-soft text-bad"
                  : "bg-accent-soft text-accent",
              )}
            >
              <Symbol size={20} aria-hidden />
            </span>
          )}
          <div className={clsx("min-w-0 flex-1", prompt && "pt-1")}>
            <h2
              id={titleId}
              className="text-base font-semibold leading-6 tracking-tight text-ink"
            >
              {title}
            </h2>
            {description && (
              <div
                id={descriptionId}
                className={clsx(
                  "text-[13px] leading-relaxed text-ink-muted",
                  prompt ? "mt-2" : "mt-1",
                )}
              >
                {description}
              </div>
            )}
          </div>
          {dismissable && (
            <button
              type="button"
              aria-label="Close"
              title="Close (Esc)"
              onClick={onClose}
              className="-me-1 -mt-1 grid size-9 shrink-0 place-items-center rounded-md text-ink-muted hover:bg-surface-muted hover:text-ink"
            >
              <X size={18} aria-hidden />
            </button>
          )}
        </header>
        {children && (
          <div
            data-dialog-body
            className={clsx(
              "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-4 sm:px-5",
              !prompt && "pt-4",
            )}
          >
            {children}
          </div>
        )}
        {footer && (
          <footer
            data-dialog-footer
            className={clsx(
              "flex shrink-0 flex-wrap items-center justify-end gap-2 px-4 py-3 sm:px-5",
              !prompt && "border-t border-line",
            )}
          >
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

interface ConfirmProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void | Promise<void>;
  title: ReactNode;
  description?: ReactNode;
  consequence?: ReactNode;
  confirmLabel?: string;
  tone?: "primary" | "danger";
  busy?: boolean;
  requireTyping?: string;
  children?: ReactNode;
}

export function ConfirmDialog(props: ConfirmProps) {
  if (!props.open) return null;
  return <Confirmation key={props.requireTyping} {...props} />;
}

function Confirmation({
  onClose,
  onConfirm,
  title,
  description,
  consequence,
  confirmLabel = "Confirm",
  tone = "primary",
  busy = false,
  requireTyping,
  children,
}: ConfirmProps) {
  const [typed, setTyped] = useState("");
  const [pending, setPending] = useState(false);
  const [failure, setFailure] = useState("");
  const inputId = useId();
  const blocked =
    Boolean(requireTyping) && typed.trim() !== requireTyping?.trim();
  const working = busy || pending;
  async function confirm() {
    if (working || blocked) return;
    setFailure("");
    try {
      const result = onConfirm();
      if (result) {
        setPending(true);
        await result;
      }
    } catch (error) {
      setFailure(
        error instanceof Error
          ? error.message
          : "Could not complete this action. Please try again.",
      );
    } finally {
      setPending(false);
    }
  }
  return (
    <DialogFrame
      open
      onClose={onClose}
      size="sm"
      prompt={tone}
      dismissable={!working}
      title={title}
      description={
        description || consequence ? (
          <div className="space-y-2">
            {description && <div>{description}</div>}
            {consequence && <div>{consequence}</div>}
          </div>
        ) : undefined
      }
      footer={
        <>
          <button
            type="button"
            disabled={working}
            onClick={onClose}
            className="min-h-10 rounded-md border border-line-strong bg-surface px-4 text-[13px] font-medium text-ink hover:bg-surface-muted disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={working || blocked}
            onClick={() => void confirm()}
            className={clsx(
              "inline-flex min-h-10 min-w-0 items-center justify-center gap-2 rounded-md px-4 py-2 text-[13px] font-semibold text-white hover:brightness-110 disabled:opacity-55",
              tone === "danger" ? styles.destructive : "bg-accent",
            )}
          >
            {working && (
              <LoaderCircle
                size={15}
                className="motion-safe:animate-spin"
                aria-hidden
              />
            )}
            {working ? "Working…" : confirmLabel}
          </button>
        </>
      }
    >
      {(children || requireTyping || failure) && (
        <div className="space-y-3">
          {children}
          {requireTyping && (
            <div>
              <label
                htmlFor={inputId}
                className="block text-[13px] leading-relaxed text-ink-muted"
              >
                Type{" "}
                <code className="select-all font-mono font-medium text-ink">
                  {requireTyping}
                </code>{" "}
                to confirm
              </label>
              <div className="relative mt-1.5">
                <input
                  id={inputId}
                  value={typed}
                  disabled={working}
                  onChange={(event) => setTyped(event.target.value)}
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  className={clsx(
                    "min-h-10 w-full rounded-md border bg-surface px-3 pe-10 font-mono text-sm text-ink",
                    blocked ? "border-line-strong" : "border-ok",
                  )}
                />
                {!blocked && (
                  <Check
                    className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-ok"
                    aria-hidden
                    size={17}
                  />
                )}
              </div>
            </div>
          )}
          {failure && (
            <p role="alert" className="text-[13px] font-medium text-bad">
              {failure}
            </p>
          )}
        </div>
      )}
    </DialogFrame>
  );
}
