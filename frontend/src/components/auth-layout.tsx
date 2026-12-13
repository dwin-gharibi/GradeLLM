"use client";

import Link from "next/link";
import { Diagram, GradingScene } from "@/components/illustration";

import { Mark } from "@/components/primitives";

export function AuthLayout({
  title,
  description,
  children,
  footer,
}: {
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  return (
    <main className="account-screen grid min-h-dvh bg-surface lg:grid-cols-[1fr_minmax(460px,44%)]">
      <Showcase />

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="flex items-center justify-between gap-3 lg:hidden">
            <Link href="/" className="flex w-fit items-center gap-2">
              <Mark className="h-6 w-6" />
              <span className="text-[15px] font-semibold tracking-tighter">
                Grade<span className="text-accent">LLM</span>
              </span>
            </Link>
            <div className="h-[58px] w-[128px]">
              <Diagram inline scene="access" />
            </div>
          </div>

          <h1 className="mt-5 text-[34px] font-bold tracking-tight lg:mt-0">
            {title}
          </h1>
          {description && (
            <p className="mt-1.5 text-[13px] leading-relaxed text-ink-muted">
              {description}
            </p>
          )}

          {children}

          {footer && (
            <div className="mt-8 text-[12px] text-ink-muted">{footer}</div>
          )}
        </div>
      </div>
    </main>
  );
}

export const CONTROL =
  "mt-1.5 w-full rounded-lg border border-line bg-surface-sunken px-3 py-2 text-[13px] " +
  "text-ink transition-shadow duration-150 placeholder:text-ink-faint " +
  "focus:border-accent/60 focus:shadow-glow focus:outline-none";

export function Labelled({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: React.ReactNode;
  children: (id: string) => React.ReactNode;
}) {
  const id = `field-${label.replace(/\W+/g, "-").toLowerCase()}`;
  return (
    <div>
      <label htmlFor={id} className="label">
        {label}
      </label>
      {children(id)}
      {hint && <p className="mt-1 text-[11.5px] text-ink-faint">{hint}</p>}
    </div>
  );
}

export function Submit({
  busy,
  children,
  disabled,
}: {
  busy: boolean;
  children: React.ReactNode;
  disabled?: boolean;
}) {
  return (
    <button
      type="submit"
      disabled={busy || disabled}
      className="w-full rounded-lg bg-accent px-3 py-2.5 text-[13px] font-medium text-white shadow-elevate transition-all duration-150 hover:brightness-110 active:brightness-95 disabled:opacity-60"
    >
      {children}
    </button>
  );
}

export function Alert({ children }: { children: React.ReactNode }) {
  return (
    <p
      role="alert"
      className="rounded-lg border border-bad/25 bg-bad-soft px-3 py-2 text-[13px] text-bad"
    >
      {children}
    </p>
  );
}

export function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p
      role="status"
      className="rounded-lg border border-ok/25 bg-ok-soft px-3 py-2 text-[13px] leading-relaxed text-ok"
    >
      {children}
    </p>
  );
}

export function Showcase() {
  return (
    <div className="account-story relative hidden overflow-hidden border-e border-line lg:flex lg:flex-col lg:justify-between lg:p-12">
      <Link href="/" className="relative flex w-fit items-center gap-2.5">
        <Mark className="h-7 w-7" />
        <span className="text-[17px] font-semibold tracking-tighter">
          Grade<span className="text-accent">LLM</span>
        </span>
      </Link>
      <div className="relative mx-auto w-full max-w-2xl py-6">
        <GradingScene />
        <h2 className="mt-3 text-[32px] font-semibold leading-[1.1] tracking-tight">
          Why 92 out of 100?
        </h2>
        <p className="mt-3 max-w-md text-sm leading-relaxed text-ink-muted">
          One test failed. The documentation missed a key detail. Select a step
          to see how those eight points add up.
        </p>
      </div>
      <Link
        href="/capabilities"
        className="w-fit text-sm text-ink-muted hover:text-ink"
      >
        See available grading tools
      </Link>
    </div>
  );
}
