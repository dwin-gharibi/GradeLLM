"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import {
  BookOpenCheck,
  Menu,
  X,
  ChevronRight,
  MousePointer2,
} from "lucide-react";

import { useAuthOptions } from "@/lib/auth-options";
import { SITE_ONLY } from "@/lib/site-mode";
import WeightExample from "@/components/weight-example";
import ReviewExample from "@/components/review-example";
import { ConnectionExample } from "@/components/connection-example";
import { GradeExample } from "@/components/grade-example";
import { Diagram, GradingScene } from "@/components/illustration";
import { Mark } from "@/components/primitives";
import { ThemeToggle } from "@/components/theme";
import { GitHubLink } from "@/components/github-link";

const sections = [
  [
    "pipeline",
    "Write the rubric",
    "Set the criteria once. Decide what a passing test earns and where you want a judge to weigh in.",
  ],
  [
    "checklist",
    "Run the checks",
    "Collect submissions from your course or repository. Run the same tests and rubric against every answer.",
  ],
  [
    "judge",
    "Return feedback",
    "Check flagged scores, add a note and publish when you’re ready. Each student sees how you reached their grade.",
  ],
] as const;
const primary =
  "inline-flex min-h-12 items-center justify-center rounded-lg bg-ink px-4 py-3 text-[14px] font-semibold text-surface transition hover:opacity-85 sm:px-6";
const secondary =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-line-strong bg-surface px-4 py-3 text-[14px] font-medium min-h-12 sm:px-5 transition hover:bg-surface-muted";

function Wordmark() {
  return (
    <span className="inline-flex items-center gap-2 text-xl font-semibold tracking-tighter">
      <Mark className="h-8 w-8" />
      <span>GradeLLM</span>
    </span>
  );
}

const footerLinks = [
  [
    "Product",
    [
      ["Sample grades", "#sample-grade"],
      ["Rubric weights", "#rubric-weights"],
      ["Instructor review", "#grade-review"],
      ["Integrations", "#integrations"],
    ],
  ],
  [
    "Teaching guides",
    [
      ["Getting started", "/docs"],
      ["Grade an assignment", "/docs/first-grade"],
      ["Supported files", "/docs/inputs"],
      ["Publish grades", "/docs/results"],
    ],
  ],
  [
    "Developers",
    [
      ["API reference", "/docs/api"],
      ["Authentication", "/docs/api#authentication"],
      ["Webhooks", "/docs/webhooks"],
      ["Self-hosting", "/docs/deployment"],
    ],
  ],
] as const;

const reference = SITE_ONLY
  ? { href: "/docs/api", label: "API reference" }
  : { href: "/capabilities", label: "Capabilities" };

export function LandingPage() {
  const { data: access, error } = useAuthOptions();
  const signIn =
    !SITE_ONLY &&
    (access?.password_login || access?.key_login || error != null);
  const create = !SITE_ONLY && access?.registration;
  const start = SITE_ONLY
    ? { href: "/docs/deployment", label: "Self-host" }
    : create
      ? { href: "/signin/new", label: "Create workspace" }
      : null;
  const [menu, setMenu] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  return (
    <div
      id="top"
      className="min-h-screen bg-surface text-ink [overflow-wrap:anywhere]"
    >
      <a
        href="#main-content"
        className="sr-only z-50 rounded-lg bg-surface p-3 focus:not-sr-only focus:fixed focus:start-2 focus:top-2"
      >
        Skip to main content
      </a>
      <header
        className="border-b border-line"
        onKeyDown={(e) => {
          if (e.key === "Escape" && menu) {
            setMenu(false);
            menuButton.current?.focus();
          }
        }}
      >
        <div className="site-rail mx-auto flex flex-wrap items-center justify-between gap-3 px-5 py-4 sm:px-8 lg:px-10">
          <a href="#top" aria-label="GradeLLM home" className="inline-flex">
            <Wordmark />
          </a>
          <nav
            aria-label="Public"
            className="hidden items-center gap-4 text-sm font-medium text-ink-muted lg:flex xl:gap-7"
          >
            <a className="hover:text-ink" href="#example">
              Sample grade
            </a>
            <a className="hover:text-ink" href="#how">
              How it works
            </a>
            <a className="hover:text-ink" href="#integrations">
              Integrations
            </a>
            <Link className="hover:text-ink" href="/docs">
              Docs
            </Link>
            <Link className="hover:text-ink" href={reference.href}>
              {reference.label}
            </Link>
          </nav>
          <div className="flex flex-wrap items-center gap-2 sm:gap-3">
            <div className="hidden sm:block">
              <ThemeToggle />
            </div>
            <GitHubLink />
            {signIn && (
              <Link
                href="/signin"
                className="rounded-md py-2 text-sm font-medium hover:text-accent"
              >
                Sign in
              </Link>
            )}
            {start && (
              <Link
                href={start.href}
                className="hidden rounded-lg bg-ink px-4 py-2 text-[13px] font-semibold text-surface hover:opacity-90 sm:block"
              >
                {start.label}
              </Link>
            )}
            <button
              ref={menuButton}
              type="button"
              aria-label={menu ? "Close navigation" : "Open navigation"}
              aria-expanded={menu}
              aria-controls="public-links"
              className="rounded-md p-2 lg:hidden"
              onClick={() => setMenu(!menu)}
            >
              {menu ? (
                <X size={20} aria-hidden />
              ) : (
                <Menu size={20} aria-hidden />
              )}
            </button>
          </div>
          <nav
            id="public-links"
            aria-label="Mobile"
            hidden={!menu}
            className="basis-full border-t border-line pt-2 text-sm font-medium lg:hidden"
            onClick={(e) => {
              if ((e.target as Element).closest("a")) setMenu(false);
            }}
          >
            <a className="block py-3" href="#example">
              Sample grade
            </a>
            <a className="block py-3" href="#how">
              How it works
            </a>
            <a className="block py-3" href="#integrations">
              Integrations
            </a>
            <Link className="block py-3" href="/docs">
              Documentation
            </Link>
            <Link className="block py-3" href={reference.href}>
              {reference.label}
            </Link>
            <div className="mt-2 flex items-center justify-between sm:hidden">
              {start && (
                <Link href={start.href} className="py-2">
                  {start.label}
                </Link>
              )}
              <ThemeToggle />
            </div>
          </nav>
        </div>
      </header>
      <main id="main-content">
        <div className="landing-hero relative isolate overflow-hidden">
          <div aria-hidden className="landing-dots" />
          <div className="site-rail mx-auto grid items-center gap-5 px-5 py-10 sm:gap-8 sm:px-8 sm:py-14 lg:grid-cols-[minmax(0,.88fr)_minmax(0,1.12fr)] lg:gap-3 lg:px-10 lg:py-12">
            <div className="min-w-0">
              <h1 className="text-[clamp(2.35rem,5.05vw,4.72rem)] font-[680] leading-[1.01] tracking-[-0.064em]">
                GradeLLM, <br />
                grade but lovely!
              </h1>
              <p className="mt-5 max-w-[29rem] text-base leading-[1.62] text-ink-muted sm:mt-6 sm:text-[18px] sm:leading-[1.6]">
                Use your rubric to grade code, notebooks and reports. Run tests,
                compare AI judges and give students a clear reason for every
                deduction.
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-2 sm:mt-8 sm:gap-3">
                {create ? (
                  <Link href="/signin/new" className={primary}>
                    Create a workspace
                  </Link>
                ) : (
                  <Link href="/docs/first-grade" className={primary}>
                    Try the tutorial
                  </Link>
                )}
                <a href="#sample-grade" className={secondary}>
                  <BookOpenCheck size={17} strokeWidth={1.8} aria-hidden />
                  Explore a grade
                </a>
              </div>
            </div>
            <div className="hero-board min-w-0">
              <GradingScene />
              <p className="flex items-center justify-center gap-2 text-center text-[13px] text-ink-muted">
                <MousePointer2 size={14} aria-hidden />
                Select a step to see how this solution earned 92%.
              </p>
            </div>
          </div>
        </div>
        <ConnectionExample />
        <section
          id="example"
          className="mx-auto grid site-rail items-center gap-9 px-5 py-16 sm:px-8 lg:grid-cols-[.92fr_1.08fr] lg:gap-14 lg:px-10 lg:py-20"
        >
          <div>
            <p className="mb-4 text-sm font-medium text-ink-muted">
              Student feedback
            </p>
            <h2 className="max-w-md text-3xl font-semibold leading-[1.08] tracking-[-0.04em] sm:text-5xl">
              “Where did I lose points?”
            </h2>
            <p className="mt-5 max-w-md text-base leading-relaxed text-ink-muted">
              Students can follow a deduction straight to the failed test, the
              notebook cell or the passage that needs another look. Try a sample
              and select a criterion.
            </p>
            <a
              href="#rubric-weights"
              className="mt-5 inline-flex items-center gap-2 text-sm font-medium text-accent hover:underline"
            >
              Try different weights <ChevronRight size={15} aria-hidden />
            </a>
          </div>
          <GradeExample />
        </section>
        <WeightExample />
        <ReviewExample />
        <section
          id="how"
          className="mx-auto border-t border-line site-rail px-5 py-16 sm:px-8 lg:px-10 lg:py-20"
        >
          <p className="mb-3 text-sm font-medium text-ink-muted">
            How it works
          </p>
          <h2 className="text-3xl font-semibold tracking-[-0.04em] sm:text-5xl">
            From assignment to gradebook
          </h2>
          <div className="mt-10 grid gap-8 md:grid-cols-3">
            {sections.map(([scene, title, description]) => (
              <article key={scene} className="walkthrough min-w-0">
                <div className="h-[clamp(180px,17vw,255px)]">
                  <Diagram inline scene={scene} />
                </div>
                <h3 className="mt-5 text-lg font-semibold tracking-tight">
                  {title}
                </h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                  {description}
                </p>
              </article>
            ))}
          </div>
          <div className="mt-16 flex flex-wrap items-center justify-between gap-6 border-t border-line pt-12">
            <div>
              <h2 className="text-2xl font-semibold tracking-tight">
                Ready to grade your first assignment?
              </h2>
              <p className="mt-2 max-w-xl text-sm leading-relaxed text-ink-muted">
                Start with a sample answer and see what your students will
                receive.
              </p>
            </div>
            {create ? (
              <Link href="/signin/new" className={primary}>
                Create workspace
              </Link>
            ) : (
              <Link href="/docs/first-grade" className={primary}>
                Open the grading guide
              </Link>
            )}
          </div>
        </section>
      </main>
      <footer className="border-t border-line bg-surface-sunken">
        <div className="mx-auto site-rail grid gap-9 px-5 py-10 sm:px-8 lg:grid-cols-[1fr_2fr] lg:px-10 lg:py-12">
          <div className="flex items-start justify-between gap-5">
            <div>
              <a
                href="#top"
                className="inline-flex"
                aria-label="GradeLLM, back to top"
              >
                <Wordmark />
              </a>
              <p className="mt-3 max-w-[29ch] text-sm leading-relaxed text-ink-muted">
                Every grade, explained.
              </p>
            </div>
            <div className="sm:hidden">
              <ThemeToggle />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-x-4 gap-y-7 sm:grid-cols-3">
            {footerLinks.map(([heading, links]) => (
              <nav key={heading} aria-label={heading} className="text-sm">
                <h2 className="mb-2 font-semibold tracking-tight">{heading}</h2>
                <ul>
                  {links.map(([label, href]) => (
                    <li key={href}>
                      <a
                        href={href}
                        className="inline-flex min-h-9 items-center py-1 text-ink-muted hover:text-ink hover:underline underline-offset-4"
                      >
                        {label}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
            ))}
          </div>
        </div>
        <div className="site-rail mx-auto px-5 sm:px-8 lg:px-10">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line py-5 text-[13px] text-ink-muted">
            <small className="text-[13px]">© 2026 GradeLLM contributors</small>
            <a
              href="/license.txt"
              className="hover:text-ink hover:underline underline-offset-4"
            >
              MIT License
            </a>
            <a
              href="#top"
              className="ms-auto hover:text-ink hover:underline underline-offset-4"
            >
              Back to top
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
