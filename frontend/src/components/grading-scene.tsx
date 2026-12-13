import { Assessment, Terminal, Tests } from "./iso-primitives";
import { Station } from "./iso-stations";
import { isTitleScene, type TitleScene } from "./page-scenes";
import { FieldGuide, TitleStation } from "./title-stations";
import styles from "./scenes.module.css";

export type Scene =
  | TitleScene
  | "rubric"
  | "question"
  | "input"
  | "score"
  | "people"
  | "archive"
  | "results"
  | "queue"
  | "compare"
  | "integrity"
  | "flag"
  | "profile"
  | "trace"
  | "inspect"
  | "connect"
  | "build"
  | "team"
  | "judge"
  | "pipeline"
  | "checklist"
  | "metrics"
  | "files"
  | "access"
  | "settings"
  | "review";

const route = "M-186 8 0 101 186 8 0-85Z";
export function GradingBoard() {
  return (
    <svg
      viewBox="0 0 660 480"
      aria-hidden="true"
      focusable="false"
      fill="none"
      stroke="var(--iso-line)"
      strokeWidth="1.15"
      strokeLinejoin="round"
      strokeLinecap="round"
      className="w-full"
    >
      <g transform="translate(330 271) scale(1 1.15470054)">
        <g stroke="var(--iso-detail)" strokeWidth=".8">
          <path opacity=".64" d="M-288 8 0 152 288 8 0-136Z" />
          <path
            strokeDasharray="2 6"
            d="M-276-46 79 131M-79 131 276-46M-262 53 64-110M-64-110 262 53"
          />
          <path d="M-146 79l-8 4m8 0-8-4M146 79l8 4m-8 0 8-4M-4 150l8 4m0-4-8 4" />
        </g>
        <path d={route} stroke="var(--iso-line)" strokeDasharray="3 5" />
        <path
          className={styles.route}
          d={route}
          pathLength="400"
          stroke="var(--iso-accent)"
          strokeWidth="2.25"
          strokeDasharray="7 93"
        />
        {[-1, 1].map((side) => (
          <g key={side} transform={"scale(" + side + " 1)"}>
            <path
              d="M-89 56-43 33l-32-16 59-29"
              stroke="var(--iso-detail)"
              strokeWidth=".8"
            />
            <circle cx="-89" cy="56" r="3" fill="var(--iso-side)" />
            <circle
              cx="-43"
              cy="33"
              r="2"
              fill="var(--iso-detail)"
              stroke="none"
            />
            <circle cx="-75" cy="17" r="2.2" fill="var(--iso-side)" />
          </g>
        ))}
        <g data-part="judge" transform="translate(0 -78) scale(1.16)">
          <Assessment />
        </g>
        <g data-part="input" transform="translate(-193 24) scale(1.1)">
          <Terminal />
        </g>
        <g data-part="score" transform="translate(193 24) scale(1.1)">
          <Terminal score />
        </g>
        <g data-part="checklist" transform="translate(0 98) scale(1.18)">
          <Tests />
        </g>
      </g>
      <g stroke="var(--iso-line)" strokeWidth=".9">
        <path d="M73 101v17l13 8M587 101v17l-13 8M385 70l30-18h49M420 384l32 19h50" />
        <g fill="var(--iso-strong)" stroke="none">
          <circle cx="86" cy="126" r="2" />
          <circle cx="574" cy="126" r="2" />
          <circle cx="385" cy="70" r="2" />
          <circle cx="420" cy="384" r="2" />
        </g>
      </g>
    </svg>
  );
}

const footprint = "M-112 6 0 62 112 6 0-50Z";

export function Sketch({
  scene,
  book = false,
}: {
  scene: Scene;
  book?: boolean;
}) {
  const object = isTitleScene(scene) ? (
    <TitleStation scene={scene} />
  ) : (
    <Station scene={scene} />
  );
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      viewBox="0 0 260 210"
      fill="none"
      className={styles.sketch + " h-full w-full"}
      stroke="var(--iso-line)"
      strokeWidth="1.45"
      strokeLinejoin="round"
      strokeLinecap="round"
    >
      <g transform="translate(130 126) scale(1 1.15470054)">
        <g stroke="var(--iso-detail)" strokeWidth=".85" pointerEvents="none">
          <path d={footprint} strokeDasharray="1.5 5" />
          <path
            d="M-103 1.5-112 6-103 10.5M-9 57.5 0 62 9 57.5M103 10.5 112 6 103 1.5M-9-45.5 0-50 9-45.5"
            strokeWidth="1.25"
          />
          <path
            className={styles.circuit}
            d={footprint}
            pathLength="200"
            stroke="var(--iso-accent)"
            strokeDasharray="6 94"
            strokeWidth="1.7"
          />
        </g>
        <g className={styles.station}>
          {book ? <FieldGuide>{object}</FieldGuide> : object}
        </g>
      </g>
    </svg>
  );
}
