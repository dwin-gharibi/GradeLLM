"use client";

import { useEffect, useId, useState } from "react";
import { usePathname } from "next/navigation";
import { pageScene } from "./page-scenes";
import { CircleHelp, Plus } from "lucide-react";
import styles from "./scenes.module.css";
import { partAt, usePartHover } from "./illustration-parts";
import { topics } from "./scene-topics";
import dynamic from "next/dynamic";
import { GradingBoard, Sketch, type Scene } from "@/components/grading-scene";

const Guide = dynamic(() => import("@/components/scene-guide"), {
  loading: () => (
    <span role="status" className="sr-only">
      Opening guide
    </span>
  ),
});

const stops = [
  [
    "input",
    "Input",
    "start-[2%] top-[16%] h-[57%] w-[34%]",
    "start-[7%] top-0",
  ],
  [
    "checklist",
    "Tests",
    "start-[32%] top-[60%] h-[35%] w-[36%]",
    "-end-[64%] top-[58%]",
  ],
  [
    "judge",
    "AI judge",
    "start-[33%] top-[1%] h-[54%] w-[34%]",
    "-end-[51%] top-[7%]",
  ],
  ["score", "Score", "end-[2%] top-[16%] h-[57%] w-[34%]", "end-[7%] top-0"],
] as const;
const journey = stops.map(([part]) => part);

function useGuideControls() {
  const [ready, setReady] = useState(false);
  const [inspected, setInspected] = useState("");
  const instructions = useId();
  const hover = usePartHover(setInspected);
  useEffect(() => setReady(true), []);
  return {
    inspected,
    instructions,
    controls: {
      ...hover,
      disabled: !ready,
      "aria-describedby": instructions,
      "aria-keyshortcuts": "ArrowLeft ArrowRight Home End",
    },
  };
}

export function GradingScene() {
  const { inspected, instructions, controls } = useGuideControls();
  const [initial, setInitial] = useState<string>();
  const [selected, setSelected] = useState<Scene | null>(null);
  return (
    <div
      className={
        "grading-board relative mx-auto w-full max-w-[780px] " + styles.board
      }
      dir="ltr"
      role="group"
      aria-label="Explore the grading process"
    >
      <span className="sr-only" id={instructions}>
        Use Left and Right to explore parts. Press Enter to open the guide.
        <span aria-live="polite">{inspected}</span>
      </span>
      <GradingBoard />
      {stops.map(([part, title, area, marker]) => (
        <button
          type="button"
          key={part}
          {...controls}
          data-target={part}
          aria-haspopup="dialog"
          aria-expanded={selected === part}
          aria-label={`Explore ${title}`}
          className={`group absolute rounded-xl ${area}`}
          onClick={(e) => {
            setInitial(partAt(e)?.dataset.pieceId);
            setSelected(part);
          }}
        >
          <span className={styles.target + " absolute " + marker}>
            {title}
            <Plus size={15} aria-hidden />
          </span>
        </button>
      ))}
      {selected && (
        <Guide
          initialPart={initial}
          scene={selected}
          steps={journey}
          onClose={() => setSelected(null)}
        />
      )}
    </div>
  );
}

const trace = "M78 98.75 120 123 175 91.25 230 123 272 98.75";

export function Diagram({
  scene: fallback,
  inline = false,
}: {
  scene: Scene;
  inline?: boolean;
}) {
  const path = usePathname() ?? "";
  const scene = pageScene(path, fallback, inline);
  const book = inline && (path === "/docs" || path.startsWith("/docs/"));
  const { inspected, instructions, controls } = useGuideControls();
  const [initial, setInitial] = useState<string>();
  const [open, setOpen] = useState<Scene | null>(null);
  const [left, right] = topics[scene].next;
  return (
    <>
      <div
        className={inline ? "mini-scene" : "scene-objects"}
        data-subject={scene}
        role="group"
        aria-label={topics[scene].title + " illustrations"}
      >
        <span className="sr-only" id={instructions}>
          Use Left and Right to explore parts. Press Enter to open the guide.
          <span aria-live="polite">{inspected}</span>
        </span>
        <div className="scene-parts" dir="ltr">
          <svg
            aria-hidden="true"
            viewBox="0 0 350 135"
            className="scene-wire"
            fill="none"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path
              d={trace}
              stroke="var(--iso-detail)"
              strokeWidth="1.2"
              strokeDasharray="1 4"
            />
            <path
              className={styles.route}
              d={trace}
              pathLength="200"
              stroke="var(--iso-accent)"
              strokeWidth="1.8"
              strokeDasharray="5 95"
            />
            {[120, 230].map((x) => (
              <g key={x} transform={`translate(${x} 123)`}>
                <ellipse
                  rx="4"
                  ry="2.5"
                  fill="rgb(var(--surface))"
                  stroke="var(--iso-line)"
                />
                <ellipse rx="1.7" ry="1" fill="var(--iso-accent)" />
              </g>
            ))}
          </svg>
          {[left, scene, right].map((part, i) => (
            <button
              type="button"
              key={part}
              aria-label={
                i === 1
                  ? "Open illustrated guide for " +
                    topics[part].title +
                    (part === "score" ? ", sample 92%" : "")
                  : "Explore " +
                    topics[part].title +
                    (part === "score" ? ", sample 92%" : "")
              }
              aria-haspopup="dialog"
              aria-expanded={open === part}
              {...controls}
              data-piece={part}
              className={"scene-launcher piece-" + i}
              onClick={(e) => {
                setInitial(partAt(e)?.dataset.pieceId);
                setOpen(part);
              }}
            >
              <Sketch scene={part} book={book && i === 1} />
              {i === 1 && (
                <CircleHelp size={24} className="guide-icon" aria-hidden />
              )}
              <span aria-hidden className={"scene-tip " + styles.caption}>
                {inspected || topics[part].title}
              </span>
            </button>
          ))}
        </div>
      </div>
      {open && (
        <Guide
          book={book && open === scene}
          initialPart={initial}
          scene={open}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}
