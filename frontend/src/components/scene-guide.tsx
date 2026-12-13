"use client";

import { useState, type KeyboardEvent } from "react";
import { ArrowLeft, ArrowRight, ArrowUpRight, Check } from "lucide-react";
import { PieceExplorer } from "./illustration-parts";
import { type Scene } from "@/components/grading-scene";
import { Dialog } from "@/components/ui/dialog";

import { topics } from "./scene-topics";
import { isTitleScene, subjects, type TitleScene } from "./page-scenes";
import { session } from "@/lib/api";
import { SITE_ONLY } from "@/lib/site-mode";
import Link from "next/link";

const tools: Record<Exclude<Scene, TitleScene>, [string, string]> = {
  rubric: ["/rubrics", "Open rubrics"],
  question: ["/assignments", "Browse questions"],
  input: ["/submissions", "View submissions"],
  score: ["/runs", "View all grades"],
  checklist: ["/settings/tests", "Manage tests"],
  judge: ["/judge", "Try a judge"],
  inspect: ["/skills", "Open Skill Lab"],
  connect: ["/integrations", "Browse integrations"],
  build: ["/plugins", "Open the library"],
  team: ["/settings/graders", "Manage graders"],
  pipeline: ["/pipelines", "Open pipelines"],
  metrics: ["/", "Open dashboard"],
  files: ["/submissions", "View submissions"],
  access: ["/settings/access", "Manage access"],
  settings: ["/settings/configuration", "Configure grading"],
  review: ["/review", "Open review queue"],
  people: ["/learners", "Browse learners"],
  profile: ["/settings/profile", "Manage account"],
  archive: ["/exports", "Open exports"],
  results: ["/scoreboards", "Open scoreboards"],
  queue: ["/queue", "View work queue"],
  compare: ["/compare", "Compare runs"],
  integrity: ["/integrity", "Check shared files"],
  flag: ["/flags", "Review flags"],
  trace: ["/evidence", "Inspect evidence"],
};

export default function SceneGuide({
  scene,
  book = false,
  steps,
  initialPart,
  onClose,
}: {
  scene: Scene;
  book?: boolean;
  steps?: Scene[];
  initialPart?: string;
  onClose: () => void;
}) {
  const sequence = steps ?? [scene, ...topics[scene].next];
  const [index, setIndex] = useState(() => sequence.indexOf(scene));
  const current = sequence[index];
  const [href, action] = isTitleScene(current)
    ? subjects[current].action
    : tools[current];
  const last = index === sequence.length - 1;
  function move(event: KeyboardEvent<HTMLElement>) {
    if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey)
      return;
    const target =
      event.key === "ArrowRight"
        ? (index + 1) % sequence.length
        : event.key === "ArrowLeft"
          ? (index + sequence.length - 1) % sequence.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? sequence.length - 1
              : null;
    if (target === null) return;
    event.preventDefault();
    setIndex(target);
    event.currentTarget.querySelectorAll("button")[target]?.focus();
  }
  return (
    <Dialog
      open
      size="lg"
      onClose={onClose}
      title={steps ? "How grading works" : topics[scene].title + " guide"}
      footer={
        <div className="flex w-full items-center gap-2">
          <span className="me-auto text-xs font-medium tabular-nums text-ink-muted">
            {index + 1} of {sequence.length}
          </span>
          <button
            type="button"
            className="inline-flex min-h-10 items-center gap-1.5 rounded-md px-2.5 text-[13px] font-medium text-ink-muted hover:bg-surface-muted hover:text-ink disabled:opacity-50"
            disabled={index === 0}
            onClick={() => setIndex(index - 1)}
          >
            <ArrowLeft size={15} aria-hidden /> Back
          </button>
          <button
            type="button"
            className="inline-flex min-h-10 items-center gap-2 rounded-md bg-accent px-4 text-[13px] font-medium text-white"
            onClick={() => (last ? onClose() : setIndex(index + 1))}
          >
            {last ? (
              <>
                Done <Check size={15} aria-hidden />
              </>
            ) : (
              <>
                Next <ArrowRight size={15} aria-hidden />
              </>
            )}
          </button>
        </div>
      }
    >
      <div
        role="group"
        aria-label="Explore steps"
        onKeyDown={move}
        className="flex flex-wrap gap-x-3 gap-y-1.5 border-b border-line sm:gap-x-5"
      >
        {sequence.map((key, i) => (
          <button
            type="button"
            key={key}
            aria-pressed={index === i}
            className="inline-flex min-h-9 min-w-0 items-center gap-1.5 border-b-2 border-transparent pb-1.5 text-[13px] font-medium text-ink-muted hover:text-ink aria-pressed:border-accent aria-pressed:text-accent"
            onClick={() => setIndex(i)}
          >
            {topics[key].title}
          </button>
        ))}
      </div>
      <PieceExplorer
        key={current}
        scene={current}
        book={book && scene === current}
        start={scene === current ? initialPart : undefined}
        onNext={() => setIndex((index + 1) % sequence.length)}
      />
      <div aria-live="polite" aria-atomic className="min-h-[8rem]">
        <h3 className="text-lg font-semibold tracking-tight">
          {topics[current].title}
        </h3>
        <p className="mt-2 text-sm leading-relaxed text-ink-muted">
          {steps && current === "judge"
            ? "The judge checks lines 8–16 of search.py and awards all 30 efficiency points. The documentation omits the sorted input requirement, so it earns 17 out of 20."
            : steps && current === "score"
              ? "The three criteria add up to 92 out of 100. In a graded run, open a criterion to see the evidence behind its score."
              : topics[current].text}
        </p>
        {steps && current === "score" && (
          <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-line pt-3">
            {[
              ["Correctness", "45 / 50"],
              ["Efficiency", "30 / 30"],
              ["Docs", "17 / 20"],
            ].map(([name, value]) => (
              <div key={name}>
                <dt className="text-xs text-ink-muted">{name}</dt>
                <dd className="mt-0.5 text-sm font-semibold tabular-nums">
                  {value}
                </dd>
              </div>
            ))}
          </dl>
        )}
        {!SITE_ONLY && !steps && session.isSignedIn() && (
          <Link
            onClick={onClose}
            href={href}
            className="mt-3 inline-flex min-h-8 items-center gap-1.5 text-sm font-semibold text-accent hover:underline"
          >
            {action} <ArrowUpRight size={15} aria-hidden />
          </Link>
        )}
      </div>
    </Dialog>
  );
}
