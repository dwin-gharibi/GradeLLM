"use client";

import { useId, useState, type KeyboardEvent, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import type { Stats } from "@/lib/api";
import styles from "./desk.module.css";
import scenes from "./scenes.module.css";

const face = "var(--iso-face)";
const top = "var(--iso-top)";
const side = "var(--iso-side)";
const line = "var(--iso-line)";
const detail = "var(--iso-detail)";
const strong = "var(--iso-strong)";
const accent = "var(--iso-accent)";

const cos30 = Math.sqrt(3) / 2;
const plane = (x: number, y: number) =>
  `matrix(${cos30} .5 ${-cos30} .5 ${x} ${y})`;
const front = (x: number, y: number) => `matrix(${cos30} -.5 0 1 ${x} ${y})`;
const left = (x: number, y: number) => `matrix(${cos30} .5 0 1 ${x} ${y})`;

function Display({
  x,
  y,
  width,
  height,
  depth,
  children,
}: {
  x: number;
  y: number;
  width: number;
  height: number;
  depth: number;
  children: ReactNode;
}) {
  const backX = x - depth * cos30;
  const backY = y - depth / 2;
  return (
    <>
      <g transform={plane(backX + width * cos30, backY - width / 2)}>
        <rect width={depth} height={width} fill={top} />
        <path
          d={`M${depth / 2} 6v${width - 12}`}
          stroke={detail}
          strokeWidth="1"
        />
      </g>
      <g transform={left(backX, backY)}>
        <rect width={depth} height={height} fill={side} />
        <path d="M4 10v8m0 4v4" stroke={detail} />
      </g>
      <g transform={front(x, y)}>
        <rect
          width={width}
          height={height}
          rx="1.5"
          fill={side}
          stroke={strong}
        />
        <rect
          x="5"
          y="5"
          width={width - 10}
          height={height - 14}
          rx="2"
          fill={face}
          stroke={line}
          strokeWidth="1.1"
        />
        {children}
      </g>
    </>
  );
}

type Shortcut = {
  href: string;
  hitArea: string;
  children: ReactNode;
};

function Detail({
  name,
  index = 0,
  motion = styles.breathe,
  origin,
  children,
}: {
  name: string;
  index?: number;
  motion?: string;
  origin?: string;
  children: ReactNode;
}) {
  return (
    <g className={styles.part} data-part={name}>
      <g
        className={styles.response}
        style={{ transformOrigin: origin, transitionDelay: `${index * 35}ms` }}
      >
        <g
          className={motion}
          style={{
            animationDelay: `-${index * 1.1}s`,
            transformOrigin: origin,
          }}
        >
          {children}
        </g>
      </g>
    </g>
  );
}

function moveShortcut(event: KeyboardEvent<HTMLDivElement>) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const links = Array.from(
    event.currentTarget.querySelectorAll<SVGAElement>("svg > a"),
  );
  const index = links.indexOf(event.target as SVGAElement);
  if (index < 0) return;
  const target = {
    ArrowLeft: index - 1,
    ArrowRight: index + 1,
    Home: 0,
    End: links.length - 1,
  }[event.key];
  if (target == null) return;
  event.preventDefault();
  links[(target + links.length) % links.length].focus();
}

function quantity(value: number | undefined, noun: string) {
  return value == null
    ? ""
    : value.toLocaleString() + " " + noun + (value === 1 ? "" : "s");
}

export function Desk({
  canGrade,
  stats,
}: {
  canGrade: boolean;
  stats?: Stats;
}) {
  const [hovered, setHovered] = useState("");
  const [focused, setFocused] = useState("");
  const [pressed, setPressed] = useState("");
  const hint = hovered || focused;
  const router = useRouter();
  const id = useId();
  const fill = (name: string) => `url(#${id}-${name})`;
  const links: Record<string, [string, string]> = {
    "/rubrics": ["Edit rubrics", "M265 223 217 195 167 224 58 161"],
    "/learners": ["Open learners", "M265 223 128 144 128 105"],
    "/assignments": ["Open assignments", "M265 223 229 202"],
    "/review": ["Open review queue", "M265 223 326 188 326 133"],
    "/grade": ["Grade a solution", "M265 223 221 198 159 234"],
    "/submissions": ["Browse submissions", "M265 223 221 198 159 234"],
    "/scoreboards": ["See scoreboards", "M265 223 331 185 379 213 438 179"],
    "/runs": ["Inspect grading runs", "M265 223 327 187 397 227 464 188"],
  };
  const notes: Record<string, string> = {
    "/rubrics": quantity(stats?.rubrics, "rubric") || "Criteria and weights",
    "/learners": quantity(stats?.learners, "learner") || "Class roster",
    "/assignments":
      quantity(stats?.assignments, "assignment") || "Questions and deadlines",
    "/review":
      stats?.awaiting_review == null
        ? "Check flagged results"
        : stats.awaiting_review.toLocaleString() + " awaiting review",
    "/grade": "Start a new grade",
    "/submissions":
      quantity(stats?.submissions, "submission") || "Submitted work",
    "/scoreboards": "Compare results",
    "/runs": quantity(stats?.runs, "run") || "Results and evidence",
  };

  function item({ href, hitArea, children }: Shortcut) {
    return (
      <a
        href={href}
        data-shortcut={href.slice(1)}
        aria-label={links[href][0]}
        aria-describedby={id + "-note-" + href.slice(1)}
        aria-keyshortcuts="ArrowLeft ArrowRight Home End"
        className={styles.shortcut}
        onMouseEnter={() => setHovered(href)}
        onMouseLeave={() => setHovered("")}
        onFocus={() => {
          setHovered("");
          setFocused(href);
        }}
        onBlur={() => setFocused("")}
        onClick={(event) => {
          if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
            return;
          event.preventDefault();
          setPressed(href);
          router.push(href);
        }}
      >
        <path d={hitArea} fill="transparent" stroke="none" />
        <g className={styles.lift}>
          <g
            className={pressed === href ? styles.pressed : undefined}
            onAnimationEnd={(event) => {
              if (event.currentTarget === event.target) setPressed("");
            }}
          >
            <g className={styles.idle}>{children}</g>
          </g>
        </g>
      </a>
    );
  }

  return (
    <div
      className="desk"
      role="group"
      aria-label="Workspace shortcuts"
      onKeyDown={moveShortcut}
      dir="ltr"
    >
      {Object.entries(notes).map(([href, note]) => (
        <span hidden key={href} id={id + "-note-" + href.slice(1)}>
          {note}
        </span>
      ))}
      <svg
        viewBox="0 0 550 244"
        fill="none"
        stroke={line}
        strokeWidth="1.45"
        strokeLinejoin="round"
        strokeLinecap="round"
      >
        <defs>
          <pattern
            id={`${id}-grid`}
            width={40 * cos30}
            height="20"
            patternUnits="userSpaceOnUse"
            stroke="none"
            fill={line}
          >
            <circle cx={10 * cos30} cy="5" r="1.15" />
            <circle cx={30 * cos30} cy="15" r="1.15" />
          </pattern>
          <pattern
            id={`${id}-hatch`}
            width="6"
            height="10.392"
            patternUnits="userSpaceOnUse"
          >
            <path d="M0 0 6 10.392" stroke={detail} strokeWidth=".85" />
          </pattern>
        </defs>
        <g pointerEvents="none" stroke={detail} strokeDasharray="3 5">
          <path d="M76 165 165 216 211 190M315 186 389 229 447 196" />
          <path d="M172 47 218 20 260 44M298 50 346 22 377 40" />
          <path
            d="M76 165 165 216 211 190M315 186 389 229 447 196"
            stroke={accent}
            strokeDasharray="9 91"
            pathLength="200"
            className={scenes.route}
            strokeWidth="2.3"
          />
        </g>
        <g stroke="none" pointerEvents="none">
          <path
            fill={fill("grid")}
            opacity=".23"
            d="M4 137 171 40 247 84 340 30 544 148 411 225 337 182 237 240 184 210 145 232Z"
          />
          <g fill={fill("hatch")} opacity=".66">
            <ellipse cx="54" cy="161" rx="33" ry="16.5" />
            <ellipse cx="128" cy="102" rx="28" ry="14" />
            <path d="M126 156 258 80 359 138 227 214ZM364 166l52-30 38 22-52 30zM437 208l87-50 15 9-87 50z" />
            <path
              d="m52 173 113 65"
              stroke={detail}
              strokeWidth="1.3"
              strokeDasharray="3 4"
            />
          </g>
        </g>

        {hint && (
          <g key={hint} pointerEvents="none" stroke={accent} aria-hidden>
            <path
              className={styles.trail}
              pathLength="1"
              d={links[hint][1]}
              strokeWidth="2"
            />
            <circle cx="265" cy="223" r="4" fill={top} strokeWidth="2" />
          </g>
        )}
        {item({
          href: "/rubrics",
          hitArea: "M8 25H75L83 161Q48 183 13 161Z",
          children: (
            <>
              <ellipse cx="47" cy="94" rx="33" ry="16.5" fill={top} />
              <ellipse cx="47" cy="94" rx="28" ry="14" fill={side} />
              {[
                "translate(6 39) rotate(-16)",
                "translate(34 19) rotate(-5)",
                "translate(66 34) rotate(9)",
              ].map((transform, i) => (
                <g key={transform} transform={transform}>
                  <Detail
                    name={`pen-${i}`}
                    motion={styles.pen}
                    index={i}
                    origin="center bottom"
                  >
                    <path d="M0 3h12v103H0Z" fill={i === 1 ? top : face} />
                    <path d="M8 7v95" stroke={detail} />
                    <path d="M0 3h12v16a6 3 0 0 1-12 0Z" fill={side} />
                    <ellipse cx="6" cy="3" rx="6" ry="3" fill={top} />
                    <path
                      d="M0 14a6 3 0 0 0 12 0"
                      stroke={line}
                      strokeWidth="1"
                    />
                    <path d="M4 9v18" stroke={strong} strokeWidth="2" />
                  </Detail>
                </g>
              ))}
              <path
                d="M14 94c0 22 66 22 66 0l-4 61c-1 20-57 20-58 0Z"
                fill={face}
              />
              <path
                d="M14 94a33 16.5 0 0 0 66 0v6a33 16.5 0 0 1-66 0Z"
                fill={top}
              />
              <path
                d="M21 115l2 32m48-32-2 32M19 149a28 14 0 0 0 56 0"
                stroke={detail}
              />
              <path d="M34 130v13m12-16v18m12-16v14" stroke={strong} />
              <g fill={top} stroke={strong}>
                {[136, 141, 133].map((y, i) => (
                  <Detail
                    key={y}
                    name={`slider-${i}`}
                    motion={styles.slider}
                    index={i}
                  >
                    <circle cx={34 + i * 12} cy={y} r="4" />
                  </Detail>
                ))}
              </g>
            </>
          ),
        })}

        {item({
          href: "/learners",
          hitArea: "M87 12H180V61L143 106H98Z",
          children: (
            <>
              <path d="M94 67l5 31c4 14 43 14 47 0l5-31Z" fill={face} />
              <path d="M95 73a27.5 13.75 0 0 0 55 0" />
              <path
                d="M103 85l2 12m6-9 1 12m10-11v13m10-14-1 12m10-15-2 12"
                stroke={detail}
                strokeWidth="1.2"
              />
              <ellipse cx="122.5" cy="67" rx="28.5" ry="14.25" fill={top} />
              <ellipse cx="122.5" cy="67" rx="22" ry="11" fill={side} />
              <g className={styles.leaves}>
                <path
                  d="M122 72Q120 34 98 24M123 71Q128 20 156 20M128 70Q141 49 155 45M117 70Q106 52 95 52"
                  strokeWidth="1.35"
                />
                {[
                  [
                    "M116 41Q84 39 83 9Q116 7 116 41Z",
                    "M116 41 94 18M103 27l-10-1m16 7-1-12",
                    "right bottom",
                    top,
                  ],
                  [
                    "M134 33Q137 2 170 7Q164 36 134 33Z",
                    "M134 33l25-19M144 25l2-10m4 6 8 1",
                    "left bottom",
                    face,
                  ],
                  [
                    "M139 52Q154 25 180 46Q164 65 139 52Z",
                    "M139 52l27-6m-13 3 6-8",
                    "left 75%",
                    face,
                  ],
                  [
                    "M110 57Q101 36 77 57Q94 70 110 57Z",
                    "M110 57H88m11 0-4-5",
                    "right 65%",
                    side,
                  ],
                ].map(([leaf, vein, origin, color], i) => (
                  <Detail
                    key={leaf}
                    name={`leaf-${i}`}
                    index={i}
                    origin={origin}
                    motion={styles.leaf}
                  >
                    <path d={leaf} fill={color} />
                    <path d={vein} stroke={strong} strokeWidth="1.2" />
                  </Detail>
                ))}
              </g>
            </>
          ),
        })}

        {item({
          href: "/assignments",
          hitArea: "M117 108 258 28 362 87V136L227 214 117 151Z",
          children: (
            <>
              <g transform={left(258 - 152 * cos30, 108)}>
                <path d="M0 0H116V40H0Q-7 38-7 20T0 0Z" fill={side} />
                <path d="M3 5h110M3 35h110" stroke={detail} />
                <path d="M7 10v20m95-20v20m5-20v20" stroke={line} />
                <Detail name="spine-label" origin="center">
                  <rect
                    x="17"
                    y="10"
                    width="66"
                    height="20"
                    rx="3"
                    fill={face}
                  />
                  <path
                    d="M24 17h32m-32 6h18"
                    stroke={strong}
                    strokeWidth="1.7"
                  />
                  <path d="M66 16v8m5-8v8m5-8v8" stroke={detail} />
                </Detail>
              </g>
              <g transform={front(258 - 36 * cos30, 166)}>
                <rect width="152" height="40" fill={side} />
                <rect width="149" y="5" height="30" rx="2" fill={top} />
                {[13, 20, 27].map((y, i) => (
                  <Detail
                    key={y}
                    name={`page-${i}`}
                    index={i}
                    motion={styles.page}
                  >
                    <path
                      d={`M4 ${y}h141`}
                      stroke="transparent"
                      strokeWidth="6"
                    />
                    <path
                      d={`M4 ${y}h141`}
                      stroke={detail}
                      strokeWidth="1.25"
                    />
                  </Detail>
                ))}
                <path d="M0 5h152M0 35h152" />
                <Detail
                  name="bookmark"
                  motion={styles.ribbon}
                  origin="center top"
                >
                  <path
                    d="M23 11H45V49L34 41 23 49Z"
                    fill={face}
                    stroke={strong}
                  />
                  <path
                    d="M27 15v25l7-5 7 5V15"
                    stroke={detail}
                    strokeWidth="1"
                  />
                  <path d="M28 23h12" stroke={accent} strokeWidth="2" />
                </Detail>
              </g>
              <g transform={plane(258, 32)}>
                <rect width="116" height="152" rx="2" fill={top} />
                <path d="M0 142h116M0 146h116M107 0v142" stroke={detail} />
                <path d="M8 136V8h90" stroke={detail} strokeDasharray="3 4" />
              </g>
            </>
          ),
        })}

        {item({
          href: "/review",
          hitArea: "M149 103 258 40 336 85 227 148Z",
          children: (
            <g transform={plane(258, 40)}>
              <rect x="5" y="5" width="90" height="126" rx="2" fill={side} />
              <rect
                x="2.5"
                y="2.5"
                width="90"
                height="126"
                rx="2"
                fill={face}
              />
              <path d="M0 0H74L90 16V126H0Z" fill={top} stroke={strong} />
              <Detail name="fold" origin="right top">
                <path d="M74 0v16h16Z" fill={side} />
              </Detail>
              <Detail name="question-title" origin="left center">
                <path d="M12 14h39" stroke={strong} strokeWidth="3" />
                <path d="M12 22h24" strokeWidth="1.7" />
              </Detail>
              <path
                d="M12 30h66M12 84h66M12 100h17M12 106h11"
                stroke={detail}
              />
              {[40, 57, 74].map((y, i) => (
                <g key={y} transform={`translate(12 ${y})`}>
                  <Detail
                    name={`criterion-${i}`}
                    index={i}
                    origin="left center"
                  >
                    <rect
                      width="63"
                      y="-8"
                      height="16"
                      stroke="none"
                      fill="transparent"
                    />
                    <rect
                      y="-5"
                      width="10"
                      height="10"
                      rx="2"
                      fill={face}
                      stroke={detail}
                    />
                    <path d={`M19 0h${[43, 34, 39][i]}`} strokeWidth="2" />
                    <path
                      className={styles.tick}
                      pathLength="1"
                      style={{ animationDelay: i * 110 + "ms" }}
                      d="m2-1 3 3 7-9"
                      stroke={strong}
                      strokeWidth="1.9"
                    />
                  </Detail>
                </g>
              ))}
              <g
                stroke={strong}
                strokeWidth="1.9"
                transform="translate(59 104) rotate(-12)"
              >
                <Detail name="stamp" index={2}>
                  <circle r="18" fill={top} />
                  <circle r="14.5" stroke={detail} strokeWidth="1.25" />
                  <path
                    className={styles.check}
                    stroke={accent}
                    d="m-8 0 5 5 11-11"
                    pathLength="1"
                    strokeWidth="2.7"
                  />
                </Detail>
              </g>
            </g>
          ),
        })}

        {item({
          href: canGrade ? "/grade" : "/submissions",
          hitArea: "m53 156 133 77-32 11L28 172Z",
          children: (
            <g transform="translate(48 162) rotate(30)">
              <g className={styles.pencil}>
                <Detail name="pencil-body">
                  <rect width="115" height="14" rx="3" fill={face} />
                  <path d="M12 0h102v4H12Z" fill={top} />
                  <path d="M12 10h102v4H12Z" fill={side} />
                  <path d="M34 7h15m4 0h4" stroke={detail} strokeWidth="1.3" />
                </Detail>
                <Detail name="pencil-tip" origin="left center" index={1}>
                  <path d="M113 0l23 7-23 7-3-4 3-3-3-3Z" fill={top} />
                  <path
                    d="m110 10 18-2m-18-4 18 2"
                    stroke={detail}
                    strokeWidth="1"
                  />
                  <path d="m128 4.5 8 2.5-8 2.5Z" fill={strong} />
                </Detail>
                <Detail name="eraser" origin="right center" index={2}>
                  <rect
                    width="16"
                    height="14"
                    rx="3"
                    fill={side}
                    stroke={strong}
                  />
                  <path d="M12 0h10v14H12Z" fill={top} />
                  <path d="M17 1v12" />
                </Detail>
              </g>
            </g>
          ),
        })}

        {item({
          href: "/scoreboards",
          hitArea: "M354 62 449 7 461 14V104L430 171 400 184 357 159Z",
          children: (
            <>
              <g transform={left(364, 157)}>
                <rect width="44" height="6" fill={side} />
              </g>
              <g transform={front(364 + 44 * cos30, 179)}>
                <rect width="60" height="6" fill={face} />
              </g>
              <g transform={plane(364 + 60 * cos30, 127)}>
                <rect width="44" height="60" rx="2" fill={top} />
                <path d="M38 8v44" stroke={detail} />
              </g>
              <g transform={left(393, 121)}>
                <rect width="14" height="34" fill={side} />
              </g>
              <g transform={front(393 + 14 * cos30, 128)}>
                <rect width="22" height="34" fill={face} />
                <path d="M5 13v16h12" stroke={detail} />
              </g>
              <Display x={364} y={70} width={108} height={84} depth={12}>
                <path
                  d="M14 34h80M14 49h80"
                  stroke={detail}
                  strokeDasharray="2 4"
                  strokeWidth="1"
                />
                <Detail name="chart-title" origin="left center">
                  <path d="M14 15h29" strokeWidth="1.9" />
                  <path d="M14 21h17" />
                </Detail>
                <path d="M14 65h80" />
                {[14, 26, 21, 36, 46].map((height, i) => (
                  <Detail
                    key={height}
                    name={`bar-${i}`}
                    index={i}
                    motion={styles.bar}
                    origin="center bottom"
                  >
                    <rect
                      x={15 + i * 16}
                      y={62 - height}
                      width="11"
                      height={height}
                      rx="1.5"
                      fill={
                        i === 4
                          ? "color-mix(in srgb, var(--iso-accent) 18%, var(--iso-face))"
                          : top
                      }
                      stroke={i === 4 ? accent : line}
                    />
                  </Detail>
                ))}
                <path d="M41 79h18" stroke={detail} strokeWidth="2" />
                <Detail name="monitor-light" motion={styles.dot}>
                  <circle cx="95" cy="79" r="1.9" fill={accent} stroke="none" />
                </Detail>
              </Display>
            </>
          ),
        })}

        {item({
          href: "/runs",
          hitArea: "M434 134 524 82 536 90V160L445 213 434 205Z",
          children: (
            <Display x={446} y={141} width={100} height={66} depth={10}>
              <path d="M40 61.5h20" stroke={line} strokeWidth="1.7" />
              <path
                d="M11 27h79M11 40h79"
                stroke={detail}
                strokeDasharray="2 4"
                strokeWidth="1"
              />
              <Detail name="run-title" origin="left center">
                <path d="M10 11h26" strokeWidth="1.9" />
                <path d="M10 17h16" />
              </Detail>
              <path d="M11 54h79V19" stroke={detail} />
              <path
                d="M12 46 29 32 42 42 64 21 76 32 88 15V52H12Z"
                fill={side}
                stroke="none"
              />
              <path
                d="M12 46 29 32 42 42 64 21 76 32 88 15"
                stroke={strong}
                strokeWidth="1.9"
              />
              <path
                className={styles.plotLine}
                pathLength="1"
                d="M12 46 29 32 42 42 64 21 76 32 88 15"
                stroke={accent}
                strokeWidth="2.6"
                pointerEvents="none"
              />
              {[
                [12, 46],
                [29, 32],
                [42, 42],
                [64, 21],
                [76, 32],
                [88, 15],
              ].map(([cx, cy], i) => (
                <Detail
                  key={cx}
                  name={`reading-${i}`}
                  index={i}
                  motion={styles.dot}
                >
                  <circle
                    cx={cx}
                    cy={cy}
                    r="3.3"
                    fill={i === 5 ? accent : top}
                  />
                </Detail>
              ))}
              <circle
                className={styles.signal}
                cx="88"
                cy="15"
                r="8"
                stroke={accent}
                strokeWidth="2"
                pointerEvents="none"
              />
            </Display>
          ),
        })}
      </svg>
      {hint && (
        <span className={"desk-hint " + styles.hint} aria-hidden>
          <b>{links[hint][0]}</b> <span>{notes[hint]}</span>
        </span>
      )}
    </div>
  );
}
