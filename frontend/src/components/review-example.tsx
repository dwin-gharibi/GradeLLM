"use client";

import Link from "next/link";
import { ChevronRight } from "lucide-react";
import { useState } from "react";
import styles from "./review-example.module.css";

const stages = [
  {
    label: "Judges",
    title: "Two judges, two scores",
    detail:
      "The first judge awards 10/10 for adding 2 and 3. The second spots a sign error and gives 5/10. The five-point gap triggers a review.",
  },
  {
    label: "Evidence",
    title: "One of two tests fails",
    detail:
      "Adding 2 and 3 returns 5, as expected. Adding −1 and −2 returns 3 instead of −3. The function takes the absolute value of the sum.",
  },
  {
    label: "Review",
    title: "The instructor awards 5/10",
    detail:
      "The rubric gives half credit for handling positive numbers only. The instructor corrects the score and records the failed test as the reason.",
  },
  {
    label: "Release",
    title: "The student sees 5/10 and a note",
    detail:
      "“Your function adds positive numbers correctly. Try adding −1 and −2 by hand. What happens to the sign when you remove abs()?”",
  },
];

const top = "var(--iso-top)";
const side = "var(--iso-side)";
const face = "var(--iso-face)";
const detail = "var(--iso-detail)";

function Ballots() {
  return (
    <>
      {["10/10", "5/10"].map((score, i) => (
        <g
          key={score}
          transform={
            i ? "matrix(1 -.5 0 1 4 -72)" : "matrix(1 .5 0 1 -76 -108)"
          }
        >
          <path d="M0 0 4-4H76L72 0Z" fill={side} />
          <path d="M72 0 76-4V85L72 89Z" fill={side} />
          <path d="M0 0H72V89H0Z" fill={top} />
          <circle cx="14" cy="14" r="5" fill={face} />
          <path
            d="M24 12H58M24 17H47M10 61H62M10 69H53M10 77H36"
            stroke={detail}
          />
          <text
            x="36"
            y="47"
            textAnchor="middle"
            fill="currentColor"
            stroke="none"
            fontSize="19"
            fontWeight="600"
          >
            {score}
          </text>
          <path
            d={i ? "M10 55H36" : "M10 55H62"}
            stroke="currentColor"
            strokeWidth="2"
          />
        </g>
      ))}
    </>
  );
}

function Evidence() {
  return (
    <>
      <g transform="matrix(1 .5 -1 .5 4 -50)">
        {[8, 4, 0].map((offset) => (
          <rect
            key={offset}
            x={offset}
            y={offset}
            width="66"
            height="82"
            rx="2"
            fill={offset ? face : top}
          />
        ))}
        <path d="M9 12H46M9 18H31" />
        <path d="M9 25H57M9 48H57M9 70H57" stroke={detail} />
        <path d="M10 37l4 4 7-9M28 36H50M28 41H44M28 57H50M28 62H44" />
      </g>
      <g transform="translate(21 -35) skewY(-26.565)">
        <g className={styles.lens}>
          <path d="M14 18 21 12 52 55Q54 59 46 61Z" fill={side} />
          <circle cx="-5" cy="-3" r="28" fill={side} />
          <circle r="28" fill={face} />
          <circle r="23" stroke="currentColor" fill={top} />
          <path d="M-7-7 7 7M7-7-7 7" stroke="currentColor" strokeWidth="2.6" />
        </g>
      </g>
    </>
  );
}

function Correction() {
  return (
    <>
      <g transform="matrix(1 .5 -1 .5 12 -48)">
        <rect x="0" y="0" width="70" height="91" rx="4" fill={side} />
        <rect x="-4" y="-4" width="70" height="91" rx="4" fill={face} />
        <rect x="1" y="2" width="60" height="80" fill={top} />
        <path d="M18 7V-3H24Q31-15 38-3H44V7Z" fill={side} />
        <path d="M9 19H41M9 27H52M9 35H33" />
        <path d="M9 45H53M9 57H53M9 69H53" stroke={detail} />
        <path
          className={styles.signature}
          d="M9 67q17-27 9-3t8-5q-4 12 9 2l7-1"
          pathLength="1"
          stroke="currentColor"
          strokeWidth="1.7"
        />
      </g>
      <g className={styles.pen}>
        <g transform="translate(-9 1) rotate(31)">
          <path d="M-7-20V-104Q0-110 7-104V-20L0 0Z" fill={top} />
          <path d="M3-21V-104L7-103V-20L0 0Z" fill={side} />
          <path d="M-7-20Q0-16 7-20M-7-89Q0-85 7-89M-7-94Q0-90 7-94" />
          <path d="M-3-91H-11V-64" stroke="currentColor" strokeWidth="2" />
          <path d="M-1-5 0 0 1-5Z" fill="currentColor" />
        </g>
      </g>
    </>
  );
}

function Envelope() {
  return (
    <g transform="matrix(1 -.5 0 1 -55 -29)">
      <path d="M0 0 55-37 110 0V66H0Z" fill={side} />
      <g className={styles.letter}>
        <path d="M7-39H103V57H7Z" fill={top} />
        <text
          x="55"
          y="-9"
          fontSize="23"
          fontWeight="600"
          fill="currentColor"
          stroke="none"
          textAnchor="middle"
        >
          5/10
        </text>
        <path d="M22 1H88M22 9H77M22 17H84" stroke={detail} />
      </g>
      <path d="M0 0 55 34 110 0V66H0Z" fill={face} />
      <path d="M0 66 48 31Q55 26 62 31L110 66Z" fill={top} />
      <circle cx="55" cy="34" r="12" stroke="currentColor" fill={top} />
      <path d="M49 34 53 38 61 29" stroke="currentColor" strokeWidth="2" />
    </g>
  );
}

const drawings = [Ballots, Evidence, Correction, Envelope];
const route = "M90 211 270 121 450 211 630 121";

function ReviewDrawing({ active }: { active: number }) {
  return (
    <svg
      className={styles.drawing}
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 720 326"
      fill="none"
      stroke="var(--iso-line)"
      strokeWidth="1.35"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <g transform="scale(1 1.15470054)">
        <g stroke={detail} strokeWidth=".9" strokeDasharray="2 6">
          <path d="M15 173.5 217 274.5M15 248.5 359 76.5M164 68 554 263M330 271 694 89M524 68 701 156.5" />
        </g>
        <path d={route} />
        <path
          key={active}
          className={styles.signal}
          d={route}
          pathLength="300"
          stroke="var(--iso-accent)"
          strokeWidth="2.8"
          strokeDasharray="10 90"
        />
        {drawings.map((Part, index) => (
          <g
            key={index}
            transform={`translate(${90 + 180 * index} ${index % 2 ? 121 : 211})`}
            data-active={index === active}
            className={styles.part}
          >
            <path
              d="M-82 0 0 41 82 0 0-41Z"
              fill={top}
              stroke={detail}
              strokeWidth=".9"
            />
            <path d="M-82 0 -61 10.5M61 10.5 82 0" stroke="currentColor" />
            <circle cy="41" r="3" fill={top} stroke="currentColor" />
            <g className={styles.object}>
              <Part />
            </g>
          </g>
        ))}
      </g>
    </svg>
  );
}

export default function ReviewExample() {
  const [active, select] = useState(0);
  return (
    <section
      id="grade-review"
      aria-labelledby="review-title"
      className="border-t border-line"
    >
      <div
        className={"site-rail mx-auto px-5 sm:px-8 lg:px-10 " + styles.layout}
      >
        <div className={styles.copy}>
          <h2 id="review-title">When judges disagree, you decide.</h2>
          <p>
            Two AI judges give the same answer different scores. Follow the
            review from the failed test to the feedback the student receives.
          </p>
          <div
            className={styles.preview}
            id="review-detail"
            aria-live="polite"
            aria-atomic="true"
          >
            <strong>{stages[active].title}</strong>
            <p>{stages[active].detail}</p>
          </div>
          <Link href="/docs/results" className={styles.guide}>
            Read the review guide <ChevronRight aria-hidden size={15} />
          </Link>
        </div>
        <div
          className={styles.diagram}
          role="group"
          aria-label="Explore a sample grade review"
        >
          <ReviewDrawing active={active} />
          {stages.map(({ label }, index) => (
            <button
              key={label}
              type="button"
              style={{ gridColumn: index + 1 }}
              aria-pressed={index === active}
              aria-controls="review-detail"
              onClick={() => select(index)}
            >
              <span>{label}</span>
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
