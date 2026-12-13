import type { ReactNode, CSSProperties } from "react";
import styles from "./scenes.module.css";

const face = "var(--iso-face)",
  side = "var(--iso-side)",
  top = "var(--iso-top)";
const line = "var(--iso-line)",
  detail = "var(--iso-detail)",
  strong = "var(--iso-strong)",
  accent = "var(--iso-accent)";

export function Plate({
  x = 0,
  y = 0,
  r,
  h = 8,
  face: cap = top,
  children,
}: {
  x?: number;
  y?: number;
  r: number;
  h?: number;
  face?: string;
  children?: ReactNode;
}) {
  return (
    <g transform={"translate(" + x + " " + y + ")"} stroke={line}>
      <path
        d={
          "M" +
          -r +
          " 0v" +
          h +
          "l" +
          r +
          " " +
          r / 2 +
          " " +
          r +
          " " +
          -r / 2 +
          "V0Z"
        }
        fill={side}
      />
      <path
        d={"M" + -r + " 0v" + h + "l" + r + " " + r / 2 + "v" + -h + "Z"}
        fill={face}
      />
      <path
        d={"M" + -r + " 0L0 " + -r / 2 + " " + r + " 0 0 " + r / 2 + "Z"}
        fill={cap}
      />
      {children}
    </g>
  );
}

const checks = [
  "Criterion",
  "Evidence",
  "Rubric weight",
  "Test results",
  "Reasoning",
  "Citations",
  "Confidence",
  "Review flags",
  "Verdict",
];
const delay = (n: number) => ({ "--offset": n + "s" }) as CSSProperties;

export function Assessment() {
  return (
    <g strokeWidth={1.1} stroke={line}>
      <g data-piece-id="Evaluation panel">
        <Plate r={87} y={-5} h={6} face={side} />
      </g>
      {[0, 1, 2, 3, 4].map((row) =>
        [0, 1, 2].map((i) => {
          const j = row - i;
          if (j < 0 || j > 2) return null;
          const key = i * 3 + j;
          const h = [33, 40, 33, 40, 50, 40, 33, 40, 33][key];
          return (
            <g
              key={key}
              data-piece-id={checks[key]}
              transform={
                "translate(" +
                (i - j) * 29 +
                " " +
                ((row - 2) * 14.5 - 6 - h) +
                ")"
              }
            >
              <g
                className={styles.core}
                style={delay(-(row * 0.48 + i * 0.075))}
              >
                <path
                  d={
                    "M-26 0v" +
                    (h - 4) +
                    "q0 4 4 6l18 9q4 2 8 0l18-9q4-2 4-6V0Z"
                  }
                  fill={side}
                />
                <path
                  d={"M-26 0v" + (h - 4) + "q0 4 4 6l18 9 4 1V13Z"}
                  stroke="none"
                  fill={face}
                />
                <path d={"M0 13V" + (h + 12)} stroke={detail} />
                <path
                  d="M-22-2-4-11q4-2 8 0l18 9q5 2 0 4L4 11q-4 2-8 0l-18-9q-5-2 0-4Z"
                  fill={top}
                />
                <g
                  transform="matrix(1 .5 -1 .5 0 -7)"
                  stroke={key === 4 ? strong : line}
                  strokeWidth={1.15}
                  strokeDasharray=".1 3.4"
                >
                  <path d="M0 0H14M0 3.4H14M0 6.8H14M0 10.2H14M0 13.6H14" />
                </g>
                {row === 4 && (
                  <g
                    transform="matrix(1 .5 0 1 -20 10)"
                    stroke={accent}
                    strokeWidth="2.2"
                  >
                    <path
                      pathLength="1"
                      className={styles.draw}
                      d="m1 10 5 5L15 3"
                    />
                  </g>
                )}
              </g>
            </g>
          );
        }),
      )}
    </g>
  );
}

function Readout() {
  return (
    <g transform="translate(94 0) scale(-1 1)">
      <g transform="translate(0 4)">
        <path
          stroke={strong}
          strokeWidth="3"
          d="M18 48q16 1 16-19a8 8 0 1 0-1 4M42 28c1-9 17-9 15 1-1 5-10 11-15 19h16M65 48l14-25"
        />
        <g stroke={strong} strokeWidth="2.3">
          <circle cx="67" cy="27" r="3" />
          <circle cx="78" cy="44" r="3" />
        </g>
        <path stroke={detail} d="M15 62h64" strokeWidth="3" />
        <path
          className={styles.draw}
          stroke={accent}
          d="M15 62h59"
          strokeWidth="3"
          pathLength="1"
        />
      </g>
    </g>
  );
}

export function Terminal({ score = false }: { score?: boolean }) {
  return (
    <g transform={score ? "scale(-1 1)" : undefined} strokeWidth={1.1}>
      {[3, 2, 1, 0].map((i) => (
        <g
          key={i}
          data-piece-id={
            score
              ? ["Overall score", "Correctness", "Efficiency", "Documentation"][
                  i
                ]
              : ["Solution", "Submission files", "Instructions", "Assignment"][
                  i
                ]
          }
          transform={"translate(" + -i * 12 + " " + -i * 6 + ")"}
        >
          <g className={styles.leaf} style={{ "--layer": i } as CSSProperties}>
            <g transform="matrix(1 -.5 0 1 -27 -56)" stroke={i ? line : strong}>
              <path
                d="M6 85 0 79q-5-5-5-9V1Q-5-5 2-5h79q5 0 8 4l4 4"
                fill={side}
              />
              <rect width="94" height="86" rx="6" fill={face} />
              <path d="M0 15H94" stroke={detail} />
              {[8, 14, 20].map((x) => (
                <circle
                  key={x}
                  cx={x}
                  cy="8"
                  r="1.45"
                  stroke="none"
                  fill={line}
                />
              ))}
              {!i &&
                (score ? (
                  <Readout />
                ) : (
                  <g>
                    <path
                      d="m32 29-10 9 10 9m31-18 10 9-10 9m-20 3 9-24"
                      stroke={strong}
                      strokeWidth="2.5"
                    />
                    <path
                      d="M17 60h12m5 0h38M24 69h23m5 0h15"
                      stroke={line}
                      strokeWidth="2.2"
                    />
                    <path
                      className={styles.caret}
                      d="M72 65v8"
                      stroke={accent}
                      strokeWidth="2.5"
                    />
                  </g>
                ))}
            </g>
          </g>
        </g>
      ))}
    </g>
  );
}

export function Tests() {
  return (
    <g strokeWidth={1.2}>
      {[2, 1, 0].map((i) => (
        <g
          key={i}
          data-piece-id={["Test outcomes", "Test cases", "Test suite"][i]}
          transform={"translate(0 " + (i * 15 - 40) + ")"}
        >
          <g
            className={styles.layer}
            style={{ "--layer": 1 - i } as CSSProperties}
          >
            <Plate r={76} h={9} face={i ? face : top}>
              <path
                d="m-68 8 16 8"
                stroke={i === 2 ? line : accent}
                strokeWidth="2"
              />
              {!i && (
                <g transform="matrix(1 .5 -1 .5 0 -27)" strokeWidth="2.4">
                  {[5, 21, 37].map((y, n) => (
                    <g key={y} transform={"translate(2 " + y + ")"}>
                      <path d="M16 5h31" stroke={line} />
                      <path
                        d={n === 2 ? "m1 1 8 8M9 1 1 9" : "m0 5 4 4L11 0"}
                        className={styles.draw}
                        pathLength="1"
                        style={delay(-n * 0.32)}
                        stroke={n === 2 ? strong : accent}
                      />
                    </g>
                  ))}
                </g>
              )}
            </Plate>
          </g>
        </g>
      ))}
    </g>
  );
}

export function Agent({ label = "Grader" }: { label?: string }) {
  return (
    <g data-piece-id={label} stroke={line} strokeWidth={1.35}>
      <Plate r={36} y={-12} h={12} />
      <Plate r={27} y={-34} h={22} />
      <Plate r={40} y={-65} h={37} />
      <g transform="matrix(1 .5 0 1 -34 -54)">
        <rect width="28" height="20" rx="4" fill={side} />
        <path d="M9 7v6m10-6v6" stroke={strong} strokeWidth="3" />
      </g>
      <path d="M12-42l18-9m-18 16 18-9M0-65v-19" />
      <circle cy="-85" r="3" fill={accent} />
    </g>
  );
}

export function Bars() {
  return (
    <g strokeWidth={1.2}>
      {[20, 41, 59, 34].map((h, i) => (
        <g
          key={i}
          data-piece-id={
            [
              "First interval",
              "Second interval",
              "Third interval",
              "Fourth interval",
            ][i]
          }
        >
          <Plate
            x={-42 + i * 28}
            y={21 - i * 14 - h}
            r={24}
            h={h}
            face={i === 2 ? accent : top}
          />
        </g>
      ))}
    </g>
  );
}
