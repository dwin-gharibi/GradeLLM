"use client";

import Link from "next/link";
import { useId, useRef, useState } from "react";
import { ChevronRight, RotateCcw } from "lucide-react";
import styles from "./weight-example.module.css";

const criteria = [
  { name: "Correctness", mark: 90, color: "var(--iso-strong)" },
  { name: "Efficiency", mark: 100, color: "var(--iso-accent)" },
  { name: "Documentation", mark: 85, color: "var(--iso-line)" },
];
const initial = [50, 30, 20];
const format = (n: number) => String(Number(n.toFixed(2)));

function distribute(basis: number[], index: number, value: number) {
  const other = (index + 1) % 3;
  const last = (index + 2) % 3;
  const split = basis[index] === 100 ? initial : basis;
  const result = [...basis];
  result[index] = value;
  result[other] = Math.round(
    ((100 - value) * split[other]) / (100 - split[index]),
  );
  result[last] = 100 - value - result[other];
  return result;
}

const half = 145;
const rise = half / Math.sqrt(3);
const centerX = 162;
const centerY = 106;
const height = 366;
const anchors = [100, 199, 298];

function Stack({
  weights,
  total,
  active,
  highlight,
  choose,
}: {
  weights: number[];
  total: number;
  active: number;
  highlight: (index: number) => void;
  choose: (index: number) => void;
}) {
  const layers = criteria.map((row, index) => {
    const before = weights.slice(0, index).reduce((sum, n) => sum + n, 0);
    const depth = weights[index] * 0.98;
    return {
      ...row,
      index,
      before,
      depth,
      y: centerY + before * 0.98 + index * 30,
    };
  });

  return (
    <div className={styles.graph} onPointerLeave={() => highlight(-1)}>
      <svg
        viewBox={`0 0 380 ${height}`}
        aria-hidden="true"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.3"
        strokeLinejoin="round"
      >
        <g stroke="var(--iso-detail)" strokeDasharray="2 5" opacity=".75">
          <path
            d={`M${centerX - half} ${centerY}v158 M${centerX + half} ${centerY}v158 M${centerX} ${centerY + rise}v158`}
          />
          <path d={`M${centerX} 12v59M7 100l112 64.66M317 100l-112 64.66`} />
        </g>
        {[...layers].reverse().map(({ name, index, color, y, depth }) => {
          const mid = y + depth / 2;
          const end = anchors[index];
          const connector = `M${centerX + half} ${mid}h14L359 ${end}h19`;
          return (
            <g
              key={name}
              className={styles.layer}
              data-active={active === index}
              data-zero={depth === 0}
              data-piece={name}
              style={{ color }}
              onPointerEnter={() => highlight(index)}
              onClick={() => choose(index)}
            >
              <path d={connector} opacity=".55" />
              <path
                className={styles.trace}
                d={connector}
                pathLength="100"
                strokeWidth="2.2"
              />
              <circle
                cx="377"
                cy={end}
                r="2.5"
                fill="currentColor"
                stroke="none"
              />
              <g transform={`translate(${centerX} ${y})`}>
                <g
                  className={styles.float}
                  style={{ animationDelay: `-${index * 0.9}s` }}
                >
                  <g className={styles.plate}>
                    <path
                      d={`M${-half} 0 0 ${rise}v${depth}l${-half} ${-rise}Z`}
                      fill="var(--iso-face)"
                    />
                    <path
                      d={`M${half} 0 0 ${rise}v${depth}l${half} ${-rise}Z`}
                      fill="var(--iso-side)"
                    />
                    <path
                      d={`M${-half} 0 0 ${-rise} ${half} 0 0 ${rise}Z`}
                      fill="var(--iso-top)"
                    />
                    <path
                      d={`M${-half + 10} 0 0 ${(half - 10) / Math.sqrt(3)} ${half - 10} 0`}
                      opacity=".4"
                    />
                    {depth > 7 && (
                      <g transform={`matrix(.8660254 .5 0 1 ${-half} 0)`}>
                        {Array.from({ length: 20 }, (_, tick) => (
                          <path
                            key={tick}
                            className={styles.tick}
                            style={{
                              animationDelay: `-${(20 - tick) * 0.13}s`,
                            }}
                            d={`M${9 + tick * 7.8} 3.5v${depth - 7}`}
                            strokeWidth={tick % 5 === 0 ? 2.4 : 1.2}
                          />
                        ))}
                      </g>
                    )}
                    {depth > 10 && (
                      <g
                        transform={`matrix(.8660254 -.5 0 1 0 ${rise + depth / 2})`}
                      >
                        <path
                          d="M12 0h143"
                          stroke="var(--iso-detail)"
                          strokeWidth="3"
                        />
                        <path
                          d={`M12 0h${(143 * criteria[index].mark) / 100}`}
                          strokeWidth="3"
                        />
                      </g>
                    )}
                    {index === 0 && (
                      <g>
                        <g transform="scale(1 .57735027) rotate(-90)">
                          <circle
                            r="94"
                            stroke="var(--iso-detail)"
                            strokeWidth="9"
                            opacity=".35"
                          />
                          {layers.map((segment) => (
                            <circle
                              key={segment.name}
                              r="94"
                              pathLength="100"
                              stroke={segment.color}
                              strokeWidth={active === segment.index ? 14 : 9}
                              strokeDasharray={`${(weights[segment.index] * segment.mark) / 100} 100`}
                              strokeDashoffset={-segment.before}
                              onPointerEnter={() => highlight(segment.index)}
                              onPointerLeave={() => highlight(0)}
                              onClick={(event) => {
                                event.stopPropagation();
                                choose(segment.index);
                              }}
                            />
                          ))}
                        </g>
                        <text x="0" y="7" className={styles.value}>
                          {format(total)}
                        </text>
                        <text x="0" y="27" className={styles.unit}>
                          out of 100
                        </text>
                      </g>
                    )}
                  </g>
                </g>
              </g>
            </g>
          );
        })}
      </svg>
      <div className={styles.keys}>
        {layers.map(({ name, index, mark }) => (
          <button
            key={name}
            type="button"
            style={{ top: `${(anchors[index] / height) * 100}%` }}
            data-active={active === index}
            onPointerEnter={() => highlight(index)}
            onFocus={() => highlight(index)}
            onBlur={() => highlight(-1)}
            onClick={() => choose(index)}
          >
            <span>{name}</span>{" "}
            <strong>{format((mark * weights[index]) / 100)}</strong>
            <span> / {weights[index]} pts</span>
            <span className="sr-only">, adjust weight</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export default function WeightExample() {
  const [weights, setWeights] = useState(initial);
  const [active, highlight] = useState(-1);
  const basis = useRef({ index: -1, values: initial });
  const sliders = useRef<(HTMLInputElement | null)[]>([]);
  const id = useId();
  const total =
    weights.reduce((sum, n, index) => sum + n * criteria[index].mark, 0) / 100;

  function update(index: number, value: number) {
    if (basis.current.index !== index)
      basis.current = { index, values: weights };
    setWeights(distribute(basis.current.values, index, value));
    highlight(index);
  }

  return (
    <section
      id="rubric-weights"
      aria-labelledby={id + "-title"}
      className="border-t border-line"
    >
      <div
        className={"site-rail mx-auto px-5 sm:px-8 lg:px-10 " + styles.layout}
      >
        <div className={styles.copy}>
          <h2 id={id + "-title"}>How much should correctness count?</h2>
          <p>
            Move a slider to see how the same answer scores under a different
            rubric. The other weights adjust to keep the total at 100%.
          </p>
        </div>
        <Stack
          weights={weights}
          total={total}
          active={active}
          highlight={highlight}
          choose={(index) => {
            highlight(index);
            sliders.current[index]?.focus();
          }}
        />
        <div className={styles.controls}>
          <fieldset>
            <legend className="sr-only">Sample rubric weights</legend>
            {criteria.map(({ name, mark, color }, index) => (
              <div
                key={name}
                className={styles.row}
                data-active={active === index}
                onPointerEnter={() => highlight(index)}
                onPointerLeave={() => highlight(-1)}
              >
                <label htmlFor={id + index}>
                  {name} <span>{mark}% earned</span>
                </label>
                <div className={styles.track}>
                  <span
                    aria-hidden
                    style={{ width: `${weights[index]}%`, background: color }}
                  />
                  <input
                    ref={(node) => {
                      sliders.current[index] = node;
                    }}
                    type="range"
                    min={0}
                    max={100}
                    step={1}
                    value={weights[index]}
                    id={id + index}
                    aria-label={`${name} weight`}
                    aria-valuetext={`${weights[index]} percent weight, ${mark} percent earned`}
                    onFocus={() => highlight(index)}
                    onBlur={() => highlight(-1)}
                    onChange={(event) =>
                      update(index, event.currentTarget.valueAsNumber)
                    }
                  />
                </div>
                <strong aria-hidden>{weights[index]}%</strong>
              </div>
            ))}
          </fieldset>
          <div className={styles.result}>
            <output aria-live="polite" aria-atomic="true">
              Sample grade <strong>{format(total)} / 100</strong>
            </output>
            <button
              type="button"
              onClick={() => {
                basis.current = { index: -1, values: initial };
                setWeights(initial);
                highlight(-1);
              }}
            >
              <RotateCcw size={14} aria-hidden /> Reset weights
            </button>
          </div>
          <Link href="/docs/grading">
            Explore rubric settings <ChevronRight size={15} aria-hidden />
          </Link>
        </div>
      </div>
    </section>
  );
}
