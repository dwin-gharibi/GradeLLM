"use client";

import Link from "next/link";
import { Check, Circle } from "lucide-react";

import { Card } from "@/components/primitives";
import type { Stats } from "@/lib/api";

export function OnboardingChecklist({ stats }: { stats: Stats | undefined }) {
  if (!stats) return null;
  if (stats.rubrics > 0 && stats.assignments > 0 && stats.submissions > 0) {
    return null;
  }

  const steps = [
    {
      done: stats.rubrics > 0,
      label: "Create or configure a grading rubric",
      href: "/settings/rubrics",
    },
    {
      done: stats.assignments > 0,
      label: "Set up your first assignment",
      href: "/settings/assignments",
    },
    {
      done: stats.submissions > 0,
      label: "Submit work or connect an integration",
      href: "/submissions",
    },
  ];

  return (
    <Card
      title="Get your workspace ready"
      subtitle="Complete these three steps to run your first evidence-based grade"
    >
      <ul className="space-y-2.5">
        {steps.map((step) => (
          <li
            key={step.href}
            className="flex items-center justify-between gap-3 text-sm"
          >
            <span className="flex items-center gap-2.5">
              <span
                aria-hidden="true"
                className={
                  step.done
                    ? "inline-flex h-5 w-5 items-center justify-center rounded-full bg-ok-soft text-xs font-semibold text-ok"
                    : "inline-flex h-5 w-5 items-center justify-center rounded-full border border-line text-xs text-ink-faint"
                }
              >
                {step.done ? (
                  <Check aria-hidden size={16} />
                ) : (
                  <Circle aria-hidden size={10} />
                )}
              </span>
              <span
                className={
                  step.done ? "text-ink-muted line-through" : "text-ink"
                }
              >
                {step.label}
              </span>
            </span>
            {!step.done && (
              <Link
                href={step.href}
                className="rounded-md border border-line px-2.5 py-1 text-xs font-medium text-ink transition hover:bg-surface-muted"
              >
                Set up
              </Link>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
