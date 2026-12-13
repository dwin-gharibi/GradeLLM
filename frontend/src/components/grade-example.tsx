"use client";
import clsx from "clsx";
import { useState } from "react";
import { FileCheck2 } from "lucide-react";
import { BrandIcon } from "@/components/brand-icon";

interface Sample {
  name: string;
  file: string;
  icon: string;
  criteria: [string, number, number, string, string][];
}
const examples: Sample[] = [
  {
    name: "Code",
    file: "search.py",
    icon: "python",
    criteria: [
      [
        "Correctness",
        45,
        50,
        "test_search.py · line 28",
        "9 of 10 tests passed. An empty list returns 0 where the specification requires −1.",
      ],
      [
        "Efficiency",
        30,
        30,
        "search.py · lines 8–16",
        "Each iteration halves the remaining range. The search uses constant extra space.",
      ],
      [
        "Documentation",
        17,
        20,
        "search.py · lines 2–6",
        "The docstring explains the input and return type. It omits the sorted input requirement.",
      ],
    ],
  },
  {
    name: "Notebook",
    file: "forecast.ipynb",
    icon: "jupyter",
    criteria: [
      [
        "Data quality",
        28,
        30,
        "Cell 3 · data preparation",
        "The notebook removes duplicate readings. Two missing timestamps remain in the training set.",
      ],
      [
        "Validation",
        32,
        40,
        "Cell 12 · evaluation",
        "The split preserves time order. The report compares only one forecast horizon.",
      ],
      [
        "Interpretation",
        26,
        30,
        "Cell 16 · discussion",
        "The conclusion explains weekday errors but leaves the holiday spike unexplained.",
      ],
    ],
  },
  {
    name: "Report",
    file: "experiment.md",
    icon: "markdown",
    criteria: [
      [
        "Method",
        34,
        35,
        "Methods · lines 12–23",
        "The sampling protocol includes duration, equipment and sample size. The calibration interval is missing.",
      ],
      [
        "Analysis",
        35,
        35,
        "Results · table 2",
        "All three reported averages match the source data and use the specified units.",
      ],
      [
        "Citations",
        26,
        30,
        "References · line 61",
        "Four of five sources include a publication date. The survey citation needs a year.",
      ],
    ],
  },
];

export function GradeExample() {
  const [index, setIndex] = useState(0);
  const [active, setActive] = useState(0);
  const example = examples[index];
  const grade = example.criteria.reduce((sum, row) => sum + row[1], 0);
  const [label, , , location, reason] = example.criteria[active];
  return (
    <section
      aria-label="Interactive grading example"
      className="relative isolate min-w-0 scroll-mt-24"
      id="sample-grade"
    >
      <div className="overflow-hidden rounded-xl border border-line bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-surface-sunken px-4 py-3 sm:px-6">
          <h2 className="flex items-center gap-2 text-xs font-medium text-ink-muted">
            <FileCheck2 size={16} aria-hidden />
            Sample grade
          </h2>
          <div
            className="flex flex-wrap items-center gap-1"
            role="group"
            aria-label="Sample submission"
          >
            {examples.map((sample, i) => (
              <button
                type="button"
                key={sample.name}
                onClick={() => {
                  setIndex(i);
                  setActive(0);
                }}
                aria-pressed={i === index}
                className={clsx(
                  "rounded-md px-2.5 py-1.5 text-xs font-medium",
                  index === i
                    ? "bg-accent-soft text-accent ring-1 ring-inset ring-accent/20"
                    : "text-ink-muted hover:bg-surface-muted",
                )}
              >
                {sample.name}
              </button>
            ))}
          </div>
        </div>
        <div className="px-4 pb-4 sm:px-6 sm:pb-6">
          <div className="flex flex-wrap items-center justify-between gap-3 py-5">
            <div className="flex min-w-0 items-center gap-3">
              <BrandIcon name={example.icon} size={42} />
              <div>
                <h3 className="font-mono text-[14px] font-semibold tracking-tight sm:text-base">
                  {example.file}
                </h3>
                <p className="mt-1 text-xs text-ink-muted">
                  3 criteria · 100 points
                </p>
              </div>
            </div>
            <div
              aria-live="polite"
              className="relative grid h-[74px] w-[74px] place-content-center text-center"
            >
              <svg
                className="absolute inset-0 h-full w-full -rotate-90"
                viewBox="0 0 80 80"
                aria-hidden="true"
                fill="none"
                strokeWidth="6"
              >
                <circle cx="40" cy="40" r="36" className="stroke-line" />
                <circle
                  cx="40"
                  cy="40"
                  r="36"
                  className="stroke-ok transition-all duration-500"
                  pathLength="100"
                  strokeDasharray={grade + " 100"}
                  strokeLinecap="round"
                />
              </svg>
              <span className="text-xl font-semibold tabular-nums tracking-tight">
                {grade}
                <span className="text-sm">%</span>
              </span>
            </div>
          </div>
          <p className="mb-2 text-xs text-ink-muted">
            Choose a criterion to see its evidence
          </p>
          <div
            role="group"
            aria-label="Sample criteria"
            className="space-y-1.5"
          >
            {example.criteria.map(([name, score, max], i) => (
              <button
                type="button"
                key={name}
                aria-pressed={active === i}
                onClick={() => setActive(i)}
                className={clsx(
                  "flex w-full items-center gap-3 rounded-lg border px-3 py-3 text-start text-[13px] font-medium transition-colors",
                  active === i
                    ? "border-accent/25 bg-accent-soft text-accent"
                    : "border-line hover:bg-surface-muted",
                )}
              >
                <span className="grow sm:w-32 sm:grow-0">{name}</span>
                <span
                  aria-hidden
                  className="hidden h-1.5 grow overflow-hidden rounded-full bg-line sm:block"
                >
                  <span
                    className={clsx(
                      "block h-full rounded-full",
                      active === i ? "bg-series-1" : "bg-ink-muted/60",
                    )}
                    style={{ width: (score / max) * 100 + "%" }}
                  />
                </span>
                <span className="font-mono text-xs tabular-nums">
                  {score} / {max}
                </span>
                <svg
                  aria-hidden
                  width="14"
                  height="14"
                  stroke="currentColor"
                  fill="none"
                  viewBox="0 0 16 16"
                  strokeWidth="1.6"
                >
                  <path d={active === i ? "m3 6 5 5 5-5" : "m6 3 5 5-5 5"} />
                </svg>
              </button>
            ))}
          </div>
          <div
            aria-live="polite"
            aria-atomic="true"
            className="mt-4 min-h-28 rounded-xl border border-line bg-surface-sunken p-4"
          >
            <p className="flex flex-wrap items-center gap-2 font-mono text-xs font-medium text-accent">
              <span className="sr-only">{label}</span>
              <svg
                aria-hidden
                width="16"
                height="16"
                viewBox="0 0 20 20"
                stroke="currentColor"
                fill="none"
                strokeWidth="1.5"
              >
                <path d="M5 3h10v14H5zM8 7h4m-4 3h4m-4 3h2" />
              </svg>
              {location}
            </p>
            <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
              {reason}
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}
