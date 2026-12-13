import type { ReactNode } from "react";
import type { Scene } from "./grading-scene";
import {
  Agent,
  Assessment,
  Bars,
  Plate,
  Terminal,
  Tests,
} from "./iso-primitives";

const face = "var(--iso-face)";
const cap = "var(--iso-top)";
const depth = "var(--iso-side)";
const line = "var(--iso-line)";
const strong = "var(--iso-strong)";
const detail = "var(--iso-detail)";
const accent = "var(--iso-accent)";
const tint = "color-mix(in srgb, var(--iso-accent) 14%, var(--iso-face))";

function Panel({
  x,
  y,
  w,
  h,
  d,
  front = face,
  top = cap,
  side = depth,
  children,
  piece,
}: {
  x: number;
  y: number;
  w: number;
  h: number;
  d: number;
  front?: string;
  top?: string;
  side?: string;
  children?: ReactNode;
  piece?: string;
}) {
  return (
    <g
      transform={`matrix(1 -.5 0 1 ${x} ${y})`}
      stroke={line}
      strokeWidth="1.3"
    >
      <g data-piece-id={piece}>
        <path d={`M0 0l${-d} ${-d}h${w}l${d} ${d}Z`} fill={top} />
        <path d={`M0 0l${-d} ${-d}v${h}l${d} ${d}Z`} fill={side} />
        <rect width={w} height={h} fill={front} />
        {d >= 12 && (
          <path
            d={`M${-d + 4} ${-d + 9}v${h - 14}M-4 1v${h - 14}`}
            stroke={detail}
            strokeWidth="0.85"
          />
        )}
      </g>
      {children}
    </g>
  );
}

function Block({
  r,
  h,
  top = cap,
  left = face,
  right = depth,
  children,
}: {
  r: number;
  h: number;
  top?: string;
  left?: string;
  right?: string;
  children?: ReactNode;
}) {
  return (
    <g stroke={line} strokeWidth="1.3">
      <path d={`M${-r} 0v${h}l${r} ${r / 2}v${-h}Z`} fill={left} />
      <path d={`M0 ${r / 2}v${h}l${r} ${-r / 2}v${-h}Z`} fill={right} />
      <path d={`M${-r} 0 0 ${-r / 2} ${r} 0 0 ${r / 2}Z`} fill={top} />
      {children && <g transform="matrix(1 .5 -1 .5 0 0)">{children}</g>}
    </g>
  );
}

function Folder() {
  return (
    <g stroke={line} strokeWidth="1.3">
      <g data-piece-id="Assignment folder">
        <g transform="matrix(1 -.5 0 1 -67 -24)">
          <path d="M0 49V-7h37l7 7h52v49Z" fill={face} />
          <path d="M9-1h19" strokeWidth="1.85" />
        </g>
        <path d="M-67 25 -31 43 65-5 29-23Z" fill={depth} />
      </g>
      {[0, 1, 2].map((i) => (
        <g
          key={i}
          data-piece-id={
            ["Source files", "Supporting files", "Submission notes"][i]
          }
        >
          <g transform={`matrix(1 -.5 0 1 ${-55 + i * 9} ${-20 + i * 4.5})`}>
            <path d="M0 43V0H68l14 14v29Z" fill={i === 1 ? cap : face} />
            <path d="M68 0v14h14" fill={depth} />
            <path d="M10 10h37M10 18h22" strokeWidth="1.85" />
          </g>
        </g>
      ))}
      <g data-piece-id="Submission record">
        <path d="M-67-7 -31 11V43L-67 25Z" fill={depth} />
        <path d="M-61 2v20l8 4V6l8 4v20l8 4V14" opacity=".62" />
        <g transform="matrix(1 -.5 0 1 -31 11)">
          <path d="M0 0H50l7-7h39v39H0Z" fill={face} />
        </g>
      </g>
      <g data-piece-id="Submission label">
        <g transform="matrix(1 -.5 0 1 -31 11)">
          <rect x="10" y="8" width="44" height="16" rx="2" fill={tint} />
          <path d="M17 16h18m5 0h7M69 1h17" strokeWidth="1.85" />
          <path d="M66 14h20M66 20h13" stroke={detail} />
        </g>
      </g>
    </g>
  );
}

function Controls() {
  return (
    <Panel piece="Workspace defaults" x={-38} y={-25} w={96} h={67} d={20}>
      {[13, 32, 51].map((y, i) => (
        <g key={y} transform={`translate(0 ${y})`}>
          <path d="M14 0h68" stroke={depth} strokeWidth="2.3" />
          <path
            d={`M14 0H${[32, 68, 47][i]}`}
            stroke={detail}
            strokeWidth="1.7"
          />
          <g data-piece-id={["Grading budget", "Step timeout", "Run quota"][i]}>
            <g transform={`translate(${[32, 68, 47][i]} 0)`}>
              <path d="M-6 6a8.5 8.5 0 0 1 12-12l4 4L-2 10Z" fill={depth} />
              <circle cx="4" cy="4" r="8.5" fill={i === 1 ? tint : face} />
              <path
                d="M4 0v7"
                stroke={i === 1 ? accent : strong}
                strokeWidth="1.85"
              />
            </g>
          </g>
        </g>
      ))}
    </Panel>
  );
}

function Rubric() {
  return (
    <Panel piece="Scoring grid" x={-43} y={-24} w={100} h={64} d={14}>
      <g data-piece-id="Performance levels">
        <path d="M1 1h98v14H1Z" fill={depth} stroke="none" />
        <path
          d="M9 8h21M47 8h6M67 8h6M87 8h6"
          stroke={strong}
          strokeWidth="1.3"
        />
      </g>
      {[80, 40, 60].map((x, i) => (
        <g key={x} transform={`translate(0 ${16 + i * 16})`}>
          <g data-piece-id={["Correctness", "Efficiency", "Documentation"][i]}>
            <rect x={x} width="20" height="16" stroke="none" fill={depth} />
            <path d="M0 0h100" />
            <path d={`M8 8h${[23, 16, 21][i]}`} strokeWidth="1.85" />
            <path
              className="rubric-mark"
              stroke={accent}
              d={`M${x + 5} 8l4 4 7-8`}
              strokeWidth="1.85"
            />
          </g>
        </g>
      ))}
      <path d="M40 0v64M60 0v64M80 0v64" />
    </Panel>
  );
}

function Question() {
  return (
    <g>
      <g data-piece-id="Assignment brief">
        <g transform="translate(-13 -1)">
          <Block r={78} h={9} />
        </g>
      </g>
      <g data-piece-id="Submission requirements">
        <g transform="translate(-13 -14)">
          <Block r={78} h={6}>
            <path d="M-27-24H0" stroke={accent} strokeWidth="1.3" />
            <path
              d="M-27-10H17M-27 1H20M-27 12H9M-27 23H-8"
              strokeWidth="1.85"
            />
          </Block>
        </g>
      </g>
      <Panel piece="Assignment prompt" x={20} y={-54} w={48} h={42} d={10}>
        <path d="M8 41v13l14-13" fill={face} />
        <path
          data-piece-id="Question"
          d="M15 14a9 8 0 1 1 14 7q-5 3-5 6m0 7v.5"
          strokeWidth="2.3"
        />
      </Panel>
    </g>
  );
}

function Person({ label }: { label: string }) {
  return (
    <g stroke={line} strokeWidth="1.3">
      <Panel piece={label} x={-23} y={-43} w={51} h={59} d={7}>
        <path d="M6 8h39" stroke={detail} />
        <g data-piece-id={label + " profile"}>
          <circle cx="25.5" cy="23" r="8.5" fill={depth} />
          <path d="M10 47a15.5 12 0 0 1 31 0Z" fill={depth} />
          <path d="M17 52H34" stroke={accent} strokeWidth="1.3" />
        </g>
      </Panel>
      <g data-piece-id={label + " badge"}>
        <g transform="matrix(1 -.5 0 1 -23 -43)">
          <rect x="17" y="-10" width="17" height="14" rx="2" fill={face} />
          <path d="M22-5h7" stroke={strong} />
        </g>
      </g>
    </g>
  );
}

function Queue() {
  return (
    <g stroke={line} strokeWidth="1.3">
      {[1, -1].map((k) => (
        <g key={k} transform={`translate(${k * 47} ${-23.5 * k})`}>
          {[0, 1, 2].map((i) => (
            <g key={i} transform={`translate(0 ${-11 - i * 18})`}>
              <g
                data-piece-id={
                  (k === 1 ? "Queued run " : "Active run ") + (i + 1)
                }
              >
                <Block r={44} h={15} top={i === 2 ? cap : face}>
                  {i === 2 && (
                    <g strokeWidth="1.65">
                      <circle r="16" fill={k === 1 ? face : tint} />
                      {k === 1 ? (
                        <path
                          d="M0-10V0l8 5"
                          stroke={strong}
                          strokeWidth="2.5"
                        />
                      ) : (
                        <path
                          d="M-5-8 9 0-5 8Z"
                          fill={accent}
                          stroke={accent}
                        />
                      )}
                    </g>
                  )}
                </Block>
                <g transform="matrix(1 .5 0 1 -44 0)">
                  <rect
                    x="6"
                    y="5"
                    width="32"
                    height="5"
                    rx="2"
                    fill={depth}
                    stroke={detail}
                  />
                  <path
                    d={`M9 7.5h${k === 1 ? 5 : [24, 18, 11][i]}`}
                    stroke={k === 1 ? line : accent}
                    strokeWidth="2"
                  />
                </g>
                <g transform="matrix(1 -.5 0 1 0 22)" stroke={detail}>
                  <path d="M8 5v5M13 5v5M18 5v5" />
                </g>
              </g>
              <g transform="matrix(1 -.5 0 1 0 22)">
                <circle
                  data-piece-id={
                    (k === 1 ? "Queue status " : "Worker status ") + (i + 1)
                  }
                  cx="33"
                  cy="7.5"
                  r="3.5"
                  fill={k === 1 ? cap : accent}
                  stroke={k === 1 ? line : accent}
                />
              </g>
            </g>
          ))}
        </g>
      ))}
    </g>
  );
}

function Compare() {
  return (
    <g stroke={line} strokeWidth="1.3">
      <path d="M-10-34 0-39 10-34V47L0 42-10 47Z" fill={depth} />
      <path d="M0-39V42" stroke={detail} />
      {[-1, 1].map((side) => (
        <g key={side} transform={`scale(${side} 1)`}>
          <Panel x={10} y={-34} w={82} h={81} d={8}>
            <path
              d="M1 1h80v16H1Z"
              fill={side === 1 ? tint : depth}
              stroke="none"
            />
            <path d="M0 17h82M13 17v64" stroke={detail} />
            <path d="M20 9h29m9 0h13" strokeWidth="2.2" />
          </Panel>
        </g>
      ))}
      <g transform="matrix(1 .5 0 1 -92 -75)">
        <path d="M7 34h55M7 51h55" stroke={detail} strokeDasharray="2 4" />
        <path d="M7 69h55" />
        {[18, 31, 42, 28].map((height, i) => (
          <g key={i} transform={`translate(${9 + 14 * i} 69)`}>
            <g
              data-piece-id={
                [
                  "First interval",
                  "Second interval",
                  "Third interval",
                  "Fourth interval",
                ][i]
              }
            >
              <rect
                y={-height}
                width="10"
                height={height}
                rx="1.5"
                stroke={i === 2 ? accent : line}
                fill={i === 2 ? tint : depth}
              />
              <path
                d={`M2 ${3 - height}h6`}
                stroke={i === 2 ? accent : line}
                strokeWidth="2"
              />
            </g>
          </g>
        ))}
      </g>
      <g transform="matrix(1 -.5 0 1 10 -34)">
        {["Test suite", "Test cases", "Test outcomes"].map((name, i) => (
          <g key={name} transform={`translate(27 ${30 + 18 * i})`}>
            <g data-piece-id={name}>
              <circle r="7.5" fill={i === 2 ? depth : tint} stroke="none" />
              <path
                d={i === 2 ? "M-4-4 4 4M4-4-4 4" : "M-5 0l4 4 7-9"}
                stroke={i === 2 ? strong : accent}
                strokeWidth="2.4"
              />
              <path d={`M14-2h${[30, 22, 26][i]}`} strokeWidth="2" />
              <path d="M14 4h16" stroke={detail} />
            </g>
          </g>
        ))}
      </g>
      <g data-piece-id="Compare evidence">
        {[-13, 9, 31].map((y) => (
          <g key={y} transform={`translate(0 ${y})`}>
            <path d="M-16 0q16-13 32 0" stroke={strong} strokeWidth="2.2" />
            <circle cx="-16" r="2" fill={strong} stroke="none" />
            <circle cx="16" r="2" fill={strong} stroke="none" />
          </g>
        ))}
      </g>
    </g>
  );
}

function Podium() {
  return (
    <g stroke={line} strokeWidth="1.3">
      {[-1, 1, 0].map((k) => (
        <g key={k} transform={`translate(${k * 49} ${k ? -27 : -2})`}>
          <g
            data-piece-id={
              k === 0 ? "First place" : k === 1 ? "Third place" : "Second place"
            }
          >
            <Block r={41} h={k ? 24 : 26} top={cap} />
            <path d="M-36 7l31 15" stroke={detail} opacity=".7" />
          </g>
        </g>
      ))}
      <g data-piece-id="Scoreboard trophy">
        <path
          d="M-21-67H-36q0 30 25 24M21-67H36Q36-37 11-43"
          stroke={line}
          strokeWidth="1.3"
        />
        <path d="M-5-38h10v19l13 7v5h-36v-5l13-7Z" fill={face} />
        <path d="M-23-70v15q0 24 23 24t23-24v-15Z" fill={face} />
        <ellipse cy="-70" rx="23" ry="10" fill={cap} />
        <ellipse cy="-70" rx="16" ry="6" fill={depth} stroke="none" />
        <path d="M-15-54q0 11 8 15" stroke={detail} strokeWidth="1.3" />
      </g>
    </g>
  );
}

function Archive() {
  return (
    <g stroke={line} strokeWidth="1.3">
      <g data-piece-id="Export archive">
        <g transform="translate(0 -30)">
          <Block r={64} h={43} />
        </g>
      </g>
      <g data-piece-id="Archive lid">
        <g transform="translate(0 -43)">
          <Block r={70} h={12} top={face} />
        </g>
      </g>
      <g data-piece-id="Export details">
        <g transform="matrix(1 .5 0 1 -52 -9)">
          <rect width="39" height="17" rx="2" fill={face} />
          <path d="M9 8h21" strokeWidth="1.85" />
        </g>
      </g>
      <g data-piece-id="Download">
        <path d="M-19-46l19 10 19-10" strokeWidth="2.3" />
        <path d="M-7-82H7v20h13L0-44l-20-18h13Z" fill={face} stroke={strong} />
      </g>
    </g>
  );
}

function Integrity({ flag }: { flag: boolean }) {
  return (
    <g>
      <g transform="translate(-27 11) scale(.76)">
        <Tests />
      </g>
      {flag ? (
        <g stroke={line} strokeWidth="1.3">
          <g data-piece-id="Flagged submission">
            <g transform="translate(23 -5)">
              <Block r={21} h={7} />
            </g>
          </g>
          <path
            data-piece-id="Flag post"
            d="M20-1v-58l6-3v61l-3 2Z"
            fill={face}
          />
          <g data-piece-id="Review flag">
            <g transform="matrix(1 -.5 0 1 26 -58)">
              <path d="M0 0h47L35 16l12 16H0Z" fill={cap} />
              <path d="M5 5h28" stroke={accent} strokeWidth="1.85" />
            </g>
          </g>
        </g>
      ) : (
        <g transform="matrix(1 -.5 0 1 6 -43)" stroke={line} strokeWidth="1.3">
          <g data-piece-id="Integrity check">
            <path d="M-9-9 21-19 51-9V16q0 23-30 37Q-9 40-9 16Z" fill={depth} />
            <path d="M-9-9 21-19 51-9 60 0 30-10 0 0Z" fill={cap} />
            <path d="M0 0 30-10 60 0v25q0 23-30 37Q0 49 0 25Z" fill={face} />
            <path d="M30 0 52 7v14q0 19-22 31Z" fill={cap} stroke="none" />
          </g>
          <path
            data-piece-id="Verified match"
            d="M16 22l10 10 18-20"
            stroke={accent}
            strokeWidth="1.85"
          />
        </g>
      )}
    </g>
  );
}

function Lock() {
  const keyOutline =
    "M11-5H69L75 0 69 5H64V11H58V5H53V8H48V5H43V11H37V5H11a12 12 0 1 1 0-10ZM-4-4a4 4 0 1 0 0 8 4 4 0 1 0 0-8Z";
  return (
    <g stroke={line} strokeWidth="1.35">
      <g data-piece-id="Access control">
        <path d="M-54-19-26-5V42L-54 28Z" fill={depth} />
        <path d="M-54-19 18-55 46-41-26-5Z" fill={cap} />
        <path d="M-26-5 46-41V6L-26 42Z" fill={face} />
        <path d="M-54-12-26 2 46-34M-54 22-26 36 46 0" stroke={detail} />
        <path d="M-49-6v24m4-22v24m4-22v24" stroke={detail} strokeWidth=".85" />
        <g transform="matrix(1 -.5 0 1 -26 -5)" stroke={detail}>
          {[10, 62].map((x) => (
            <g key={x} fill={depth}>
              <circle cx={x} cy="14" r="2" />
              <circle cx={x} cy="33" r="2" />
            </g>
          ))}
        </g>
      </g>
      {[
        [-21, -21.5],
        [13, -38.5],
      ].map(([x, y], i) => (
        <g key={x} transform={`translate(${x} ${y})`}>
          <g data-piece-id={i ? "Key permissions" : "Member permissions"}>
            <path d="M-9-1v2a9 4.5 0 0 0 18 0v-2" fill={depth} />
            <ellipse cy="-1" rx="9" ry="4.5" fill={cap} />
            <ellipse cy="-1" rx="7" ry="3.5" fill={strong} stroke="none" />
          </g>
        </g>
      ))}
      <g data-piece-id="Lock shackle">
        <path
          d="M-27-22.5V-46.5C-27-59.2-16.7-74.65-4-81S19-82.2 19-69.5V-39.5A6 3 0 0 1 7-39.5V-63.5C7-69.6 2.1-72.05-4-69S-15-58.6-15-52.5V-22.5A6 3 0 0 1-27-22.5Z"
          fill={cap}
        />
        <path
          d="M-24-20V-48C-24-59-15-72.5-4-78S16-79 16-68V-37"
          stroke={detail}
        />
        <path
          d="M-18-20V-51C-18-58.7-11.7-68.1-4-72S10-73 10-65V-37"
          stroke={detail}
        />
        <path d="M-26-27q5 4 10 0M8-44q5 4 10 0" stroke={detail} />
      </g>
      <g transform="matrix(1 -.5 0 1 10 .5)">
        <g data-piece-id="Key cylinder">
          <circle r="14" fill={depth} />
          <circle cx="2" cy="2" r="14" fill={cap} />
          <circle cx="2" cy="2" r="11" stroke={accent} fill={tint} />
          <path d="M0 3a5 5 0 1 1 4 0l2 7h-8Z" fill={strong} stroke="none" />
        </g>
      </g>
      <g data-piece-id="Service key">
        <g transform="matrix(1 -.5 1 .5 9 45)">
          <path d={keyOutline} fill={depth} fillRule="evenodd" />
        </g>
        <g transform="matrix(1 -.5 1 .5 9 42)">
          <path d={keyOutline} fill={cap} fillRule="evenodd" />
          <path d="M17-1H66" stroke={detail} />
          <path d="M16 2H32" stroke={accent} strokeWidth="1.8" />
        </g>
      </g>
    </g>
  );
}

function Document({ review }: { review: boolean }) {
  return (
    <g>
      <Panel piece="Original submission" x={-64} y={-42} w={82} h={79} d={7} />
      <g data-piece-id={review ? "Review notes" : "Evidence report"}>
        <Panel x={-50} y={-35} w={82} h={79} d={7}>
          <path d="M11 12h30" stroke={strong} strokeWidth="2.6" />
          <path d="M11 19h60" stroke={detail} />
          <path d="M11 29h48M11 37h35M11 64h27" strokeWidth="1.7" />
          <path d="M11 44h54v13H11Z" fill={tint} stroke="none" />
          <path d="M11 44v13M17 50.5h31" stroke={accent} strokeWidth="2" />
        </Panel>
      </g>
      <g transform="matrix(1 -.5 0 1 34 -9)" stroke={line} strokeWidth="1.3">
        <g data-piece-id={review ? "Review stamp" : "Magnifier"}>
          {!review && (
            <g transform="rotate(-35)">
              <rect x="-4" y="23" width="8" height="16" fill={depth} />
              <rect x="-7" y="34" width="14" height="38" rx="4" fill={face} />
              <path d="M-7 40H7M-7 65H7M-3 43V62" stroke={detail} />
            </g>
          )}
          <circle r="28" cx="-5" cy="-5" fill={depth} />
          <circle r="28" fill={face} />
          <circle
            r="22"
            stroke={review ? accent : strong}
            fill={review ? tint : cap}
          />
        </g>
        {review ? (
          <path
            data-piece-id="Approval"
            d="M-14 0l10 10 18-21"
            stroke={accent}
            strokeWidth="2.8"
          />
        ) : (
          <g data-piece-id="Cited lines">
            <path d="M-15-4h30v8h-30Z" fill={tint} stroke="none" />
            <path d="M-12-9H9M-12 9H4" strokeWidth="1.85" />
            <path d="M-12 0H12" stroke={accent} strokeWidth="2.6" />
          </g>
        )}
      </g>
    </g>
  );
}

function Evidence() {
  return (
    <g stroke={line} strokeWidth="1.3">
      <g data-piece-id="Evidence link">
        <path
          className="signal-trace"
          d="M-74 8 0 45 68 11"
          strokeWidth="1.85"
          stroke={detail}
          strokeDasharray="4 5"
        />
        <ellipse cy="45" rx="6" ry="3" fill={tint} stroke={accent} />
        <path d="M13 34l9 0-2 6" stroke={accent} strokeWidth="2" />
      </g>
      <g transform="translate(-52 4) scale(.76)">
        <Terminal />
      </g>
      {["Test suite", "Test cases", "Test outcomes"].map((label, i) => (
        <g key={label} transform={`translate(52 ${8 - i * 14})`}>
          <g data-piece-id={label}>
            <Block r={50} h={9} top={i === 2 ? cap : face}>
              {i === 2 && (
                <g>
                  <circle cy="-6" r="13" fill={tint} stroke={accent} />
                  <path d="M-7-6l5 5 10-11" stroke={accent} strokeWidth="2.5" />
                  <path d="M-16 13h32M-16 19H6" strokeWidth="1.85" />
                </g>
              )}
            </Block>
            <path
              d="M-43 8l14 7"
              stroke={i === 2 ? accent : line}
              strokeWidth="2"
            />
            <path d="M9 25l30-15" stroke={detail} />
          </g>
        </g>
      ))}
    </g>
  );
}

function Pipeline() {
  return (
    <g>
      <path
        data-piece-id="Stage connections"
        d="M-74 0 0-37 74 0 0 37Z"
        stroke={detail}
        strokeWidth="1.85"
        strokeDasharray="4 5"
      />
      {[
        [0, -37],
        [-74, 0],
        [74, 0],
        [0, 37],
      ].map(([x, y], i) => (
        <g transform={`translate(${x} ${y - 16})`} key={i}>
          <g
            data-piece-id={
              [
                "Parallel stage",
                "Pipeline input",
                "Final grade",
                "Sequential stage",
              ][i]
            }
          >
            <Block r={29} h={16} top={cap} />
          </g>
          <g
            data-piece-id={
              ["Add a stage", "Start grading", "Completed", "Remove a stage"][i]
            }
          >
            <g transform="matrix(1 .5 -1 .5 0 0)">
              <path
                d={
                  [
                    "M-8 0h16M0-8V8",
                    "M-5-8l13 8-13 8Z",
                    "M-9 0l6 6 12-12",
                    "M-8 0h16",
                  ][i]
                }
                stroke={line}
                strokeWidth="1.85"
              />
            </g>
          </g>
        </g>
      ))}
    </g>
  );
}

function Connectors() {
  return (
    <g>
      <path
        data-piece-id="Event routing"
        className="signal-trace"
        d="M-74-37 74 37M74-37-74 37"
        strokeDasharray="4 4"
        stroke={detail}
        strokeWidth="1.85"
      />
      <g data-piece-id="Event source">
        <Plate r={34} y={-11} h={11} />
      </g>
      <g data-piece-id="Connection hub">
        <Plate r={30} y={-22} h={11} face={cap} />
      </g>
      <path
        data-piece-id="Add a connection"
        d="M-10-22H10M0-29v14"
        stroke={strong}
        strokeWidth="1.85"
      />
      {["github", "gitlab", "telegram", "moodle"].map((slug, i) => (
        <g
          key={slug}
          transform={`translate(${i % 2 ? 63 : -63} ${i > 1 ? 31.5 : -31.5})`}
        >
          <g
            data-piece-id={
              ["GitHub", "GitLab", "Telegram", "Moodle"][i] + " connection"
            }
          >
            <g transform="translate(0 -6)">
              <Block r={32} h={6} />
            </g>
          </g>
          <g data-piece-id={["GitHub", "GitLab", "Telegram", "Moodle"][i]}>
            <Panel x={-14} y={-31} w={34} h={34} d={7}>
              <image
                style={{ filter: "grayscale(1)" }}
                href={`/brand-icons/${slug}.svg`}
                width="26"
                height="26"
                x="4"
                y="4"
              />
            </Panel>
          </g>
        </g>
      ))}
    </g>
  );
}

function Build() {
  return (
    <g>
      <g transform="translate(0 -48)">
        <Block r={39} h={30} />
      </g>
      {[
        [-41, -27.5],
        [41, -27.5],
        [0, -7],
        [0, -57.5],
      ].map(([x, y], i) => (
        <g transform={`translate(${x} ${y})`} key={i}>
          <g
            data-piece-id={
              ["Skill", "Plugin", "Inspection", "New extension"][i]
            }
          >
            <Block r={39} h={30} />
            <g transform="matrix(1 .5 0 1 -39 0)" stroke={detail}>
              <path d="M8 11h23m-23 7h14" />
            </g>
            <g transform="matrix(1 -.5 0 1 0 19.5)" stroke={detail}>
              <path d="M11 10v10m6-10v10m6-10v10m6-10v10" />
            </g>
          </g>
          <g
            data-piece-id={
              [
                "Skill configuration",
                "Plugin configuration",
                "Inspection settings",
                "Add extension",
              ][i]
            }
          >
            <g transform="matrix(1 .5 -1 .5 0 0)">
              {i === 3 ? (
                <g stroke={accent}>
                  <circle r="15" fill={tint} />
                  <path d="M-9 0h18M0-9v18" strokeWidth="2.5" />
                </g>
              ) : (
                <g transform={`translate(${[-9, 9, 9][i]} ${[9, -9, 9][i]})`}>
                  <circle r="6.5" fill={depth} stroke={line} />
                  <path d="M-5 2q5-6 10 0" stroke={detail} />
                </g>
              )}
            </g>
          </g>
        </g>
      ))}
    </g>
  );
}

export function Station({ scene }: { scene: Scene }) {
  switch (scene) {
    case "rubric":
      return <Rubric />;
    case "question":
      return <Question />;
    case "score":
    case "input":
      return (
        <g transform="translate(0 17) scale(.82)">
          <Terminal score={scene === "score"} />
        </g>
      );
    case "judge":
      return <Assessment />;
    case "settings":
      return <Controls />;
    case "files":
      return <Folder />;
    case "people":
    case "profile":
      return (
        <g>
          {scene === "people" && (
            <>
              <g transform="translate(-53 -14) scale(.79)">
                <Person label="First learner" />
              </g>
              <g transform="translate(53 -14) scale(.79)">
                <Person label="Second learner" />
              </g>
            </>
          )}
          <g
            transform={
              scene === "profile"
                ? "translate(0 10) scale(1.19)"
                : "translate(0 13)"
            }
          >
            <Person
              label={scene === "profile" ? "Account" : "Selected learner"}
            />
          </g>
        </g>
      );
    case "queue":
      return <Queue />;
    case "results":
      return <Podium />;
    case "compare":
      return <Compare />;
    case "archive":
      return <Archive />;
    case "integrity":
    case "flag":
      return (
        <g transform="translate(5 -1) scale(1.16)">
          <Integrity flag={scene === "flag"} />
        </g>
      );
    case "trace":
      return <Evidence />;
    case "metrics":
      return (
        <g>
          <g transform="translate(13 6) scale(.94)">
            <Bars />
          </g>
          <path
            data-piece-id="Score trend"
            d="m-86-9 20-26 16 8 38-45m-15 4 15-4 1 15"
            stroke={detail}
            strokeWidth="2.3"
          />
        </g>
      );
    case "team":
      return (
        <g>
          <g data-piece-id="Delegated skills">
            <path
              d="M-66-18 0 15 66-18M-62-8 0 23 62-8"
              stroke={detail}
              strokeDasharray="3 4"
            />
            <path
              d="M-47-4l8 8-12-1M47-4l-8 8 12-1"
              stroke={accent}
              strokeWidth="2.1"
            />
          </g>
          {[-1, 1].map((k) => (
            <g key={k} transform={`translate(${k * 67} -11) scale(.72)`}>
              <Agent
                label={
                  k === 1
                    ? "Documentation specialist"
                    : "Correctness specialist"
                }
              />
            </g>
          ))}
          <g transform="translate(0 14)">
            <Agent label="Lead grader" />
          </g>
          <Panel piece="Reviewer brief" x={-10} y={15} w={62} h={33} d={5}>
            <path d="M8 8h25m-25 8h20M8 24h14" strokeWidth="1.75" />
            <path d="m38 17 6 6 11-14" strokeWidth="2.5" stroke={accent} />
          </Panel>
        </g>
      );
    case "pipeline":
      return <Pipeline />;
    case "connect":
      return <Connectors />;
    case "checklist":
      return (
        <g transform="scale(1.18)">
          <Tests />
        </g>
      );
    case "build":
      return <Build />;
    case "access":
      return <Lock />;
    case "inspect":
    case "review":
      return <Document review={scene === "review"} />;
  }
}
