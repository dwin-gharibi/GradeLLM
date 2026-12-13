import clsx from "clsx";
import {
  CircleAlert,
  CircleCheck,
  Clock3,
  FileSearch,
  Info,
  LockKeyhole,
  RefreshCw,
  TriangleAlert,
  WifiOff,
  type LucideIcon,
} from "lucide-react";
import type { ReactNode } from "react";

const tones = {
  info: {
    icon: Info,
    frame: "border-accent/20 bg-accent-soft",
    ink: "text-accent",
  },
  success: {
    icon: CircleCheck,
    frame: "border-ok/25 bg-ok-soft",
    ink: "text-ok",
  },
  warning: {
    icon: TriangleAlert,
    frame: "border-warn/25 bg-warn-soft",
    ink: "text-warn",
  },
  error: {
    icon: CircleAlert,
    frame: "border-bad/25 bg-bad-soft",
    ink: "text-bad",
  },
};

export function Notice({
  tone = "info",
  title,
  icon,
  children,
  action,
  role = tone === "error" ? "alert" : "status",
  className,
}: {
  tone?: keyof typeof tones;
  title?: ReactNode;
  icon?: LucideIcon;
  children?: ReactNode;
  action?: ReactNode;
  role?: "alert" | "status" | "note";
  className?: string;
}) {
  const style = tones[tone];
  const Glyph = icon ?? style.icon;
  return (
    <div
      className={clsx(
        "flex min-w-0 items-start gap-2.5 rounded-lg border px-4 py-3 text-[13px] leading-5 text-ink [overflow-wrap:anywhere]",
        style.frame,
        className,
      )}
    >
      <Glyph
        aria-hidden
        size={17}
        className={clsx("mt-0.5 shrink-0", style.ink)}
      />
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-4 gap-y-2">
        <div
          className="min-w-0 flex-1 basis-52"
          role={role}
          aria-atomic={role === "note" ? undefined : true}
        >
          {title && <div className="font-semibold">{title}</div>}
          {children != null && (
            <div className={clsx(title && "mt-0.5 text-ink-muted")}>
              {children}
            </div>
          )}
        </div>
        {action && <div className="max-w-full">{action}</div>}
      </div>
    </div>
  );
}

export function RetryAction({
  onRetry,
  busy = false,
}: {
  onRetry: () => void;
  busy?: boolean;
}) {
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => onRetry()}
      className="inline-flex min-h-8 items-center gap-1.5 rounded-md border border-line-strong bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:border-accent/60 disabled:opacity-60"
    >
      <RefreshCw
        size={14}
        aria-hidden
        className={busy ? "motion-safe:animate-spin" : ""}
      />
      {busy ? "Retrying…" : "Try again"}
    </button>
  );
}

export function requestFailure(error: unknown) {
  const status =
    error &&
    typeof error === "object" &&
    "status" in error &&
    typeof error.status === "number"
      ? error.status
      : undefined;
  const message =
    error instanceof Error
      ? error.message
      : typeof error === "string"
        ? error
        : "";
  const detail = /^Request failed \(\d{3}\)$/i.test(message) ? "" : message;
  if (status === 401 || status === 403) {
    return {
      icon: LockKeyhole,
      title: status === 401 ? "Sign in again" : "Access restricted",
      message:
        detail ||
        (status === 401
          ? "Your session has expired."
          : "Check your workspace and permissions."),
    };
  }
  if (status === 404) {
    return {
      icon: FileSearch,
      title: "Item unavailable",
      message: detail || "Check the link and the active workspace.",
    };
  }
  if (status === 429) {
    return {
      icon: Clock3,
      title: "Request limit reached",
      message: detail || "Wait a moment before trying again.",
    };
  }
  if (status && status >= 500) {
    return {
      icon: CircleAlert,
      title: "Server error",
      message:
        detail ||
        "The server encountered an unhandled error. Try again in a moment.",
    };
  }
  if (
    !status &&
    /^(failed to fetch|fetch failed|load failed|networkerror when attempting to fetch resource\.?)$/i.test(
      message,
    )
  ) {
    return {
      icon: WifiOff,
      title: "Can’t reach GradeLLM",
      message: "Check your connection and try again.",
    };
  }
  return {
    icon: CircleAlert,
    title: "Request failed",
    message: detail || "The request did not complete.",
  };
}
