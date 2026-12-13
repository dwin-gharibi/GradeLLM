"use client";

import { Diagram } from "@/components/illustration";
import { useEffect } from "react";

export default function ScreenError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("screen failed to render", error);
  }, [error]);

  return (
    <div className="mx-auto max-w-xl py-16 text-center">
      <div className="panel px-6 py-8">
        <div className="mx-auto mb-4 h-[136px] max-w-xs">
          <Diagram inline scene="inspect" />
        </div>
        <h1 className="text-xl font-semibold text-ink">
          We couldn’t load this page
        </h1>
        <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
          Try again. If the problem continues, reload the page.
        </p>

        <pre className="mt-4 overflow-x-auto whitespace-pre-wrap break-words rounded-md border border-bad/30 bg-bad-soft px-3 py-2.5 text-start font-mono text-[11.5px] text-bad">
          {error.message || String(error)}
        </pre>

        {error.digest && (
          <p className="mt-2 font-mono text-[11px] text-ink-faint">
            digest {error.digest}
          </p>
        )}

        <div className="mt-5 flex justify-center gap-2">
          <button
            type="button"
            onClick={reset}
            className="rounded-md bg-accent px-3 py-1.5 text-[12.5px] font-medium text-white shadow-elevate transition-all hover:brightness-110"
          >
            Try again
          </button>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="rounded-md border border-line bg-surface-muted px-3 py-1.5 text-[12.5px] font-medium text-ink transition-colors hover:border-line-strong"
          >
            Reload the page
          </button>
        </div>
      </div>
    </div>
  );
}
