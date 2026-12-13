"use client";

import { useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  ScanSearch,
} from "lucide-react";
import Link from "./guide-link";
import { Sketch, type Scene } from "@/components/grading-scene";
import { usePartHover } from "@/components/illustration-parts";
import styles from "./system-map.module.css";

const steps: {
  title: string;
  scene: Scene;
  section: string;
  learn: string;
  owner: string;
  detail: string;
  check: string;
}[] = [
  {
    title: "Submit",
    scene: "pack",
    section: "trust",
    learn: "Access checks",
    owner: "Console and API",
    detail:
      "The console sends the learner’s files to the Django API. The API checks the caller’s role in the selected workspace before accepting the attempt.",
    check:
      "Keep the submission ID. You can grade this attempt again without uploading a second copy.",
  },
  {
    title: "Store",
    scene: "storage",
    section: "data",
    learn: "Storage boundaries",
    owner: "PostgreSQL and file storage",
    detail:
      "PostgreSQL records the learner, assignment, file paths and checksums. Original uploads go to a shared volume or a private bucket such as MinIO. The worker can retrieve those bytes again for a second run.",
    check:
      "Check the receipt, then grade a practice upload. A successful API storage check only proves the API can reach the store.",
  },
  {
    title: "Queue",
    scene: "queue",
    section: "queues",
    learn: "Queue placement",
    owner: "Redis and Celery",
    detail:
      "A grading request pins a rubric version. Once the database transaction commits, the dispatcher publishes a run ID to a queue that can handle the entire plan.",
    check:
      "A queued run needs a consumer for its specific queue. Check the age of the oldest pending run.",
  },
  {
    title: "Investigate",
    scene: "sandbox",
    section: "isolation",
    learn: "Sandbox isolation",
    owner: "Worker and sandbox",
    detail:
      "The worker verifies original file sizes and hashes before creating a sandbox. An isolated reviewer gets a fresh copy from storage, without another reviewer’s edits or the bucket credentials.",
    check:
      "Inspect Tests and Agents for refused commands, incomplete checks and time limits.",
  },
  {
    title: "Score",
    scene: "gateway",
    section: "routing",
    learn: "Model routing",
    owner: "Judges and scoring",
    detail:
      "The scoring service combines available evidence using each criterion’s weights. It records the contributors and flags grades that require review.",
    check:
      "Open Breakdown to see which sources counted. Compare with Judge arena when a panel disagrees.",
  },
  {
    title: "Release",
    scene: "dispatch",
    section: "records",
    learn: "Release records",
    owner: "Review and delivery",
    detail:
      "Release controls when the learner sees the result. Connectors can deliver notifications for selected events. Delivery attempts have their own status.",
    check:
      "Check the release timestamp, then the delivery log. A failed notification does not require a new grade.",
  },
];

export default function SystemMap() {
  const [active, select] = useState(0);
  const hover = usePartHover();
  const current = steps[active];
  return (
    <div className={styles.map}>
      <div
        role="group"
        aria-label="Stages of a grading run"
        className={styles.path}
        onKeyDown={(event) => {
          const delta =
            event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
          if (!delta) return;
          event.preventDefault();
          const index = (active + delta + steps.length) % steps.length;
          select(index);
          event.currentTarget.querySelectorAll("button")[index].focus();
        }}
      >
        {steps.map(({ title, scene }, i) => {
          const Arrow = i === 2 ? ArrowDown : i > 2 ? ArrowLeft : ArrowRight;
          return (
            <button
              type="button"
              key={title}
              {...hover}
              aria-pressed={active === i}
              aria-controls="stage-description"
              onClick={() => select(i)}
            >
              <span className={styles.picture}>
                <Sketch scene={scene} />
              </span>
              <span className={styles.caption}>
                <span>0{i + 1}</span>
                {title}
              </span>
              {i < 5 && (
                <Arrow size={18} className={styles.arrow} aria-hidden />
              )}
            </button>
          );
        })}
      </div>
      <div
        id="stage-description"
        className={styles.detail}
        aria-live="polite"
        aria-atomic="true"
      >
        <div className={styles.stage}>
          <span>
            {active + 1} / {steps.length}
          </span>
          <strong>{current.owner}</strong>
          <Link href={"#" + current.section}>
            {current.learn} <ArrowUpRight size={15} aria-hidden />
          </Link>
        </div>
        <p>{current.detail}</p>
        <div className={styles.check}>
          <ScanSearch size={17} aria-hidden />
          {current.check}
        </div>
        {current.scene === "storage" && (
          <p>
            <Link href="/docs/minio">Set up MinIO</Link> ·{" "}
            <Link href="/docs/minio#verify">Verify the complete file path</Link>
          </p>
        )}
      </div>
    </div>
  );
}
