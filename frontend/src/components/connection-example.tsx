"use client";

import Link from "next/link";
import Image from "next/image";
import { useState } from "react";
import {
  ChevronRight,
  ClipboardCheck,
  GitCommitHorizontal,
  NotebookTabs,
  Webhook,
} from "lucide-react";
import { SITE_ONLY } from "@/lib/site-mode";
import styles from "./connection-example.module.css";

const sources = [
  ["github", "GitHub", "Import a repository from GitHub."],
  ["gitlab", "GitLab", "Collect submitted code from GitLab."],
  ["moodle", "Moodle", "Collect answers to a Moodle assignment."],
  [
    "googleclassroom",
    "Classroom",
    "Import work from a Google Classroom course.",
  ],
  ["canvas", "Canvas", "Collect submissions for a Canvas assignment."],
  ["figma", "Figma", "Bring in a design from Figma."],
] as const;
const channels = [
  ["telegram", "Telegram", "Send a review alert to a private Telegram chat."],
  [
    "discord",
    "Discord",
    "Notify a staff channel on Discord when grading finishes.",
  ],
  [
    "googlesheets",
    "Sheets",
    "Record published grades in a private Google Sheet.",
  ],
  ["ntfy", "ntfy", "Push review requests to a private ntfy topic."],
  ["", "Webhook", "Send a signed grade event to your own service."],
] as const;

function Cables({
  selected,
  reverse = false,
}: {
  selected: number;
  reverse?: boolean;
}) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 180 300"
      preserveAspectRatio="none"
      className={styles.cables}
      data-reverse={reverse}
    >
      {sources.map(([id], index) => {
        const y = 25 + 50 * index;
        const port = 135 + 6 * index;
        const path = `M2 ${y} H28 C 85 ${y} 70 ${port} 146 ${port} H180`;
        return (
          <g key={id} data-active={selected === index}>
            <path d={path} />
            <circle cx="3" cy={y} r="2" />
            {selected === index && (
              <path className={styles.current} d={path} pathLength={100} />
            )}
          </g>
        );
      })}
    </svg>
  );
}

function Grader() {
  return (
    <a
      href="#sample-grade"
      className={styles.grader}
      aria-label="Inspect the sample grade"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 132 156"
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinejoin="round"
        fill="none"
      >
        {[2, 1, 0].map((level) => (
          <g key={level} transform={`translate(66 ${44 + level * 27})`}>
            <g className={styles.plate}>
              <path
                d="M-56 0v12L0 44.33l56-32.33V0"
                fill="rgb(var(--surface))"
              />
              <path
                d="M0 32.33v12M-49 10l14 8.08M-31 20.4l5 2.89"
                stroke="rgb(var(--ink-muted))"
              />
              <path
                d="M-56 0 0-32.33 56 0 0 32.33Z"
                fill="rgb(var(--surface-sunken))"
              />
              {!level && (
                <g transform="matrix(.866 .5 -.866 .5 0 -2)">
                  <path
                    d="M-11 2 -2 11 15-9"
                    stroke="rgb(var(--accent-ink))"
                    strokeWidth="4"
                    strokeLinecap="round"
                  />
                  <rect
                    x="-25"
                    y="-25"
                    width="50"
                    height="50"
                    rx="7"
                    opacity=".28"
                  />
                </g>
              )}
            </g>
          </g>
        ))}
      </svg>
    </a>
  );
}

export function ConnectionExample() {
  const [source, chooseSource] = useState(0);
  const [destination, chooseDestination] = useState(0);
  const [slug, platform, description] = sources[source];
  const repo = slug === "github" || slug === "gitlab";
  const direct = repo
    ? "Commit status"
    : slug === "figma"
      ? "Review queue"
      : "Gradebook";
  const DirectIcon = repo
    ? GitCommitHorizontal
    : slug === "figma"
      ? ClipboardCheck
      : NotebookTabs;
  const output = repo
    ? "Report the test outcome on the original commit."
    : slug === "figma"
      ? "Flag uncertain scores for instructor review."
      : "Return the published score to the original gradebook.";
  const targets = [["", direct, output], ...channels] as const;
  const [, target, message] = targets[destination];
  const directory = SITE_ONLY
    ? "/docs/connectors"
    : "/capabilities?section=integrations";
  function options(incoming: boolean) {
    const selected = incoming ? source : destination;
    const pick = incoming ? chooseSource : chooseDestination;
    return (
      <div
        className={styles.options}
        role="group"
        aria-label={incoming ? "Submission source" : "Result destination"}
      >
        {(incoming ? sources : targets).map(([id, title], index) => (
          <button
            key={title}
            type="button"
            aria-pressed={selected === index}
            onClick={() => pick(index)}
          >
            {id ? (
              <span
                aria-hidden
                className={styles.mark}
                style={{ maskImage: "url(/brand-icons/" + id + "-mono.svg)" }}
              >
                <Image
                  unoptimized
                  loading="lazy"
                  src={"/brand-icons/" + id + "-mono.svg"}
                  alt=""
                  width={21}
                  height={21}
                />
              </span>
            ) : index === 0 ? (
              <DirectIcon aria-hidden size={21} />
            ) : (
              <Webhook aria-hidden size={21} />
            )}
            <span>{title}</span>
          </button>
        ))}
      </div>
    );
  }
  return (
    <section
      id="integrations"
      aria-labelledby="connect-title"
      className="border-y border-line"
    >
      <div
        className={"site-rail mx-auto px-5 sm:px-8 lg:px-10 " + styles.layout}
      >
        <div className={styles.copy}>
          <h2 id="connect-title">Connect your tools.</h2>
          <p>
            Choose where students submit work and where you want to send the
            results.
          </p>
          <div aria-live="polite" aria-atomic="true" className={styles.preview}>
            <strong>
              {platform} · {target}
            </strong>
            <p>
              {description} {message}
            </p>
          </div>
          <Link href={directory} className={styles.directory}>
            {SITE_ONLY ? "Set up a connector" : "Browse built-in connectors"}{" "}
            <ChevronRight aria-hidden size={15} />
          </Link>
        </div>
        <div className={styles.diagram}>
          <div className={styles.heading}>Submissions</div>
          <span aria-hidden className={styles.centerTitle}>
            GradeLLM
          </span>
          <div className={styles.heading}>Results</div>
          {options(true)}
          <div className={styles.wiring}>
            <Cables selected={source} />
            <Grader />
            <Cables selected={destination} reverse />
          </div>
          {options(false)}
        </div>
      </div>
    </section>
  );
}
