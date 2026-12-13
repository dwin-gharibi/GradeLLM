"use client";

import clsx from "clsx";
import { Table2, ChartNoAxesColumn } from "lucide-react";
import styles from "./charts.module.css";
import { useId, useMemo, useState } from "react";

export const SERIES = [
  "var(--series-1)",
  "var(--series-2)",
  "var(--series-3)",
  "var(--series-4)",
  "var(--series-5)",
] as const;

export const MODALITY_SLOT: Record<string, number> = {
  execution: 0,
  static: 1,
  rule: 2,
  judge: 3,
  vision: 4,
  human: 4,
};

export function seriesColor(index: number): string {
  return `rgb(${SERIES[index % SERIES.length]})`;
}

export function modalityColor(modality: string): string {
  return seriesColor(MODALITY_SLOT[modality] ?? 4);
}

function niceCeiling(value: number): number {
  if (value <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  return Math.ceil(value / magnitude) * magnitude;
}

export interface Bucket {
  label: string;
  count: number;
}

export function Histogram({
  buckets,
  height = 132,
  highlight,
}: {
  buckets: Bucket[];
  height?: number;
  highlight?: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const max = niceCeiling(Math.max(1, ...buckets.map((b) => b.count)));
  const total = buckets.reduce((sum, b) => sum + b.count, 0);

  if (total === 0) {
    return <Empty>No grades have been released yet.</Empty>;
  }

  return (
    <div>
      <div className="relative">
        {[0.25, 0.5, 0.75, 1].map((fraction) => (
          <div
            key={fraction}
            aria-hidden
            className="absolute inset-x-0 border-t border-line/70"
            style={{ bottom: `${fraction * 100}%` }}
          />
        ))}
        <div
          className="flex items-end gap-[3px]"
          style={{ height }}
          role="img"
          aria-label={`Score distribution across ${total} graded submissions`}
        >
          {buckets.map((bucket, index) => {
            const ratio = bucket.count / max;
            const isHot = highlight === bucket.label;
            return (
              <div
                key={bucket.label}
                className="group relative flex h-full flex-1 flex-col justify-end"
                onMouseEnter={() => setHover(index)}
                onMouseLeave={() => setHover(null)}
              >
                <span className="viz-count">{bucket.count}</span>
                {hover === index && (
                  <Tooltip>
                    {bucket.count} submission{bucket.count === 1 ? "" : "s"}{" "}
                    scored {bucket.label}%
                  </Tooltip>
                )}
                <div
                  className={clsx(
                    "viz-mark animate-grow rounded-t-[3px] transition-opacity duration-200",
                    hover !== null && hover !== index && "opacity-45",
                  )}
                  style={{
                    height: `${Math.max(ratio * 100, bucket.count > 0 ? 2 : 0)}%`,
                    animationDelay: `${index * 22}ms`,
                    background: isHot
                      ? "rgb(var(--annotate))"
                      : "rgb(var(--series-1) / 0.86)",
                  }}
                />
              </div>
            );
          })}
        </div>
      </div>
      <div className="h-px w-full bg-line" />
      <div className="mt-1.5 flex gap-[3px]">
        {buckets.map((bucket, index) => (
          <div
            key={bucket.label}
            className={clsx(
              "label flex-1 text-center",
              highlight === bucket.label && "text-annotate",
            )}
          >
            {index % 2 === 0 ? bucket.label.split("-")[0] : ""}
          </div>
        ))}
      </div>
    </div>
  );
}

export interface Point {
  label: string;
  value: number | null;
}

type Scale = "integer" | "decimal" | "fraction";

function chartTicks(peak: number, scale: Scale) {
  if (scale === "fraction") return [1, 0.75, 0.5, 0.25, 0];
  const unit = 10 ** Math.floor(Math.log10(peak / 4));
  const steps = scale === "integer" ? [1, 2, 5, 10] : [1, 2, 2.5, 5, 10];
  const step = Math.max(
    scale === "integer" ? 1 : 0,
    (steps.find((n) => n * unit >= peak / 4) ?? 10) * unit,
  );
  const top = Math.ceil(peak / step);
  return Array.from(
    { length: top + 1 },
    (_, i) => +((top - i) * step).toPrecision(10),
  );
}

const shortDay = new Intl.DateTimeFormat(undefined, {
  month: "short",
  day: "numeric",
  timeZone: "UTC",
});
const longDay = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  month: "short",
  day: "numeric",
  year: "numeric",
  timeZone: "UTC",
});

export function dayLabel(label: string, full = false) {
  if (!/^\d{4}-\d\d-\d\d$/.test(label)) return label;
  const day = new Date(label + "T00:00:00Z");
  return Number.isFinite(day.getTime())
    ? (full ? longDay : shortDay).format(day)
    : label;
}

export function TimeSeries({
  points,
  height = 132,
  color = "rgb(var(--series-1))",
  format = (v: number) => String(v),
  area = true,
  scale,
  view = "line",
  name = "Time series",
}: {
  points: Point[];
  height?: number;
  color?: string;
  format?: (value: number) => string;
  area?: boolean;
  scale?: Scale;
  view?: "bars" | "line";
  name?: string;
}) {
  const gradientId = useId();
  const [cursor, setCursor] = useState<number | null>(null);
  const values = points
    .map((p) => p.value)
    .filter((v): v is number => v !== null);
  if (!values.length) return <Empty>Nothing recorded in this window.</Empty>;
  const peak = Math.max(...values);
  if (peak === 0) {
    return (
      <div
        className="flex flex-col items-center justify-center gap-1 text-center text-sm text-ink-muted"
        style={{ height }}
      >
        <ChartNoAxesColumn size={22} aria-hidden />
        <strong className="text-2xl font-semibold text-ink">{format(0)}</strong>
        <span>
          Across {values.length} recorded {values.length === 1 ? "day" : "days"}
        </span>
      </div>
    );
  }

  const ticks = chartTicks(
    peak,
    scale ?? (values.every(Number.isInteger) ? "integer" : "decimal"),
  );
  const max = ticks[0];
  const count = points.length;
  const index = Math.min(cursor ?? count - 1, count - 1);
  const active = points[index];
  const x = (i: number) => ((i + 0.5) * 100) / count;
  const y = (value: number) => (1 - value / max) * 100;
  const groups: number[][] = [];
  points.forEach((point, i) => {
    if (point.value === null) return;
    if (i === 0 || points[i - 1].value === null) groups.push([]);
    groups[groups.length - 1].push(i);
  });
  const coordinate = (i: number) => x(i) + "," + y(points[i].value!);
  const labels = [
    ...new Set(
      [0, 0.25, 0.5, 0.75, 1].map((ratio) => Math.round((count - 1) * ratio)),
    ),
  ];
  const valueText =
    active.value === null ? "No observation" : format(active.value);

  function inspect(element: HTMLElement, clientX: number) {
    const box = element.getBoundingClientRect();
    if (box.width > 0) {
      setCursor(
        Math.max(
          0,
          Math.min(
            count - 1,
            Math.floor(((clientX - box.left) * count) / box.width),
          ),
        ),
      );
    }
  }

  return (
    <div className={styles.timeline} dir="ltr">
      <div className={styles.axis} aria-hidden style={{ height }}>
        {ticks.map((tick) => (
          <span key={tick}>{format(tick)}</span>
        ))}
      </div>
      <div className={styles.plot} style={{ height }}>
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          role="img"
          aria-label={`${name}, ${count} points, peak ${format(peak)}`}
          className="absolute inset-0 h-full w-full overflow-visible"
        >
          {ticks.map((tick) => (
            <line
              key={tick}
              x1={0}
              x2={100}
              y1={y(tick)}
              y2={y(tick)}
              stroke="rgb(var(--line))"
              strokeWidth="1"
              strokeDasharray={tick ? "3 5" : undefined}
              vectorEffect="non-scaling-stroke"
            />
          ))}
          {view === "line" && (
            <>
              <defs>
                <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={color} stopOpacity="0.18" />
                  <stop offset="100%" stopColor={color} stopOpacity="0.01" />
                </linearGradient>
              </defs>
              {groups.map((group, i) => {
                const start = group[0];
                const end = group[group.length - 1];
                const path = "M" + group.map(coordinate).join(" L");
                return (
                  <g key={start}>
                    {i > 0 && (
                      <path
                        d={`M${coordinate(groups[i - 1].at(-1)!)} L${coordinate(start)}`}
                        fill="none"
                        stroke={color}
                        strokeDasharray="2 5"
                        opacity="0.45"
                        vectorEffect="non-scaling-stroke"
                      />
                    )}
                    {group.length > 1 && (
                      <>
                        {area && (
                          <path
                            d={`${path} L${x(end)},100 L${x(start)},100 Z`}
                            fill={`url(#${gradientId})`}
                          />
                        )}
                        <path
                          d={path}
                          fill="none"
                          stroke={color}
                          strokeWidth="2.25"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          vectorEffect="non-scaling-stroke"
                          className="viz-mark"
                        />
                      </>
                    )}
                  </g>
                );
              })}
            </>
          )}
        </svg>
        {points.map((point, i) => {
          if (point.value === null) return null;
          const bar = view === "bars";
          const isolated =
            points[i - 1]?.value == null && points[i + 1]?.value == null;
          if (
            !bar &&
            !isolated &&
            count > 32 &&
            i !== cursor &&
            i !== count - 1
          )
            return null;
          if (!bar)
            return (
              <svg
                key={i}
                aria-hidden
                viewBox="0 0 10 10"
                data-active={cursor === i}
                className={styles.dot}
                style={{ left: x(i) + "%", top: y(point.value) + "%" }}
              >
                <circle className="viz-mark" cx="5" cy="5" r="5" fill={color} />
              </svg>
            );
          return (
            <span
              key={i}
              aria-hidden
              className={styles.bar}
              style={{
                left: x(i) + "%",
                backgroundColor: color,
                width: `min(2.75rem, ${68 / count}%)`,
                height: 100 - y(point.value) + "%",
                opacity: cursor === null ? 0.86 : cursor === i ? 1 : 0.42,
              }}
            />
          );
        })}
        {cursor !== null && (
          <div className={styles.guide} style={{ left: x(index) + "%" }} />
        )}
        <div
          className={styles.scrubber}
          role="slider"
          tabIndex={0}
          aria-label={name + " by date"}
          aria-valuemin={1}
          aria-valuemax={count}
          aria-valuenow={index + 1}
          aria-valuetext={dayLabel(active.label, true) + ", " + valueText}
          onFocus={() => setCursor((i) => i ?? count - 1)}
          onBlur={() => setCursor(null)}
          onKeyDown={(event) => {
            switch (event.key) {
              case "ArrowRight":
              case "ArrowUp":
                setCursor(Math.min(index + 1, count - 1));
                break;
              case "ArrowLeft":
              case "ArrowDown":
                setCursor(Math.max(0, index - 1));
                break;
              case "Home":
                setCursor(0);
                break;
              case "End":
                setCursor(count - 1);
                break;
              case "Escape":
                setCursor(null);
                break;
              default:
                return;
            }
            event.preventDefault();
          }}
          onPointerDown={(event) => {
            event.currentTarget.focus({ preventScroll: true });
            inspect(event.currentTarget, event.clientX);
          }}
          onPointerMove={(event) => inspect(event.currentTarget, event.clientX)}
          onPointerLeave={(event) => {
            if (event.pointerType !== "touch") setCursor(null);
          }}
          onPointerCancel={() => setCursor(null)}
        />
        {cursor !== null && (
          <div
            role="tooltip"
            className={styles.tip}
            style={{
              left: `clamp(min(5.75rem, 50%), ${x(index)}%, max(50%, 100% - 5.75rem))`,
              ...(active.value !== null && active.value > max / 2
                ? { bottom: 8 }
                : { top: 8 }),
            }}
          >
            <span>{dayLabel(active.label, true)}</span>
            <strong>{valueText}</strong>
          </div>
        )}
        <div aria-hidden className={styles.dates}>
          {labels.map((i) => (
            <span
              key={i}
              data-middle={i === Math.round((count - 1) / 2)}
              style={{ left: x(i) + "%" }}
            >
              {dayLabel(points[i].label)}
            </span>
          ))}
        </div>
      </div>
    </div>
  );
}

export interface Segment {
  key: string;
  label: string;
  value: number;
  color?: string;
}

export function StackedBar({
  segments,
  height = 28,
  showLabels = true,
}: {
  segments: Segment[];
  height?: number;
  showLabels?: boolean;
}) {
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  if (total <= 0) return <Empty>Nothing contributed to this score.</Empty>;

  return (
    <div
      className="flex w-full gap-[3px] overflow-hidden rounded"
      style={{ height }}
    >
      {segments.map((segment) => {
        const share = segment.value / total;
        return (
          <div
            key={segment.key}
            className="viz-mark group relative flex items-center justify-center first:rounded-s last:rounded-e"
            style={{
              width: `${share * 100}%`,
              background: segment.color ?? modalityColor(segment.key),
            }}
            title={`${segment.label}: ${(share * 100).toFixed(0)}%`}
          >
            {showLabels && share > 0.14 && (
              <span className="rounded bg-black/75 px-1 font-mono text-[10px] text-white">
                {(share * 100).toFixed(0)}%
              </span>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function Legend({ items }: { items: Segment[] }) {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
      {items.map((item) => (
        <li
          key={item.key}
          className="flex items-center gap-1.5 text-xs text-ink-muted"
        >
          <span
            aria-hidden
            className="h-2.5 w-2.5 shrink-0 rounded-[3px]"
            style={{ background: item.color ?? modalityColor(item.key) }}
          />
          {item.label}
        </li>
      ))}
    </ul>
  );
}

export interface JudgeMark {
  judge: string;
  ratio: number;
}

export function JudgeSpread({
  marks,
  consensus,
  height = 56,
}: {
  marks: JudgeMark[];
  consensus?: number;
  height?: number;
}) {
  const [hover, setHover] = useState<string | null>(null);
  if (marks.length === 0) return <Empty>No judge scored this criterion.</Empty>;

  const spread =
    Math.max(...marks.map((m) => m.ratio)) -
    Math.min(...marks.map((m) => m.ratio));

  return (
    <div className="relative" style={{ height }}>
      <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
      {[0.25, 0.5, 0.75].map((tick) => (
        <div
          key={tick}
          aria-hidden
          className="absolute top-1/2 h-1.5 w-px -translate-y-1/2 bg-line-strong"
          style={{ left: `${tick * 100}%` }}
        />
      ))}
      {consensus !== undefined && (
        <div
          className="absolute top-1/2 h-7 w-px -translate-x-1/2 -translate-y-1/2 bg-ink/70"
          style={{ left: `${consensus * 100}%` }}
          title={`Consensus ${(consensus * 100).toFixed(0)}%`}
        />
      )}
      {marks.map((mark, index) => (
        <div
          key={mark.judge}
          className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2"
          style={{ left: `${mark.ratio * 100}%` }}
          onMouseEnter={() => setHover(mark.judge)}
          onMouseLeave={() => setHover(null)}
        >
          <span
            className="viz-mark block h-3 w-3 rounded-full"
            style={{
              background: seriesColor(index),
              boxShadow: "0 0 0 2px rgb(var(--viz-surface))",
            }}
          />
          {hover === mark.judge && (
            <Tooltip>
              {mark.judge} · {(mark.ratio * 100).toFixed(0)}%
            </Tooltip>
          )}
        </div>
      ))}
      <div className="absolute inset-x-0 bottom-0 flex justify-between">
        <span className="label">0%</span>
        <span className={clsx("label", spread > 0.15 && "text-warn")}>
          spread {(spread * 100).toFixed(0)} pts
        </span>
        <span className="label">100%</span>
      </div>
    </div>
  );
}

function Tooltip({
  children,
  style,
}: {
  children: React.ReactNode;
  style?: React.CSSProperties;
}) {
  return (
    <div
      className="animate-fade-in pointer-events-none absolute -top-9 z-10 -translate-x-1/2 whitespace-nowrap rounded-md border border-line-strong bg-surface px-2 py-1 text-[11.5px] text-ink shadow-elevate-lg"
      style={{ left: "50%", ...style }}
      role="status"
    >
      {children}
    </div>
  );
}

function Empty({ children }: { children: React.ReactNode }) {
  return (
    <p className="py-6 text-center text-[12px] text-ink-faint">{children}</p>
  );
}

export function DataTable({
  columns,
  rows,
  caption,
}: {
  columns: string[];
  rows: (string | number)[][];
  caption?: string;
}) {
  return (
    <table className="w-full text-xs">
      {caption && <caption className="sr-only">{caption}</caption>}
      <thead>
        <tr className="border-b border-line">
          {columns.map((column, index) => (
            <th
              key={column}
              scope="col"
              className={clsx(
                "label py-1.5",
                index === 0 ? "text-start" : "text-end",
              )}
            >
              {column}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, rowIndex) => (
          <tr key={rowIndex} className="border-b border-line/60 last:border-0">
            {row.map((cell, index) => (
              <td
                key={index}
                className={clsx(
                  "py-1.5 tabular-nums",
                  index === 0
                    ? "text-start text-ink"
                    : "text-end font-mono text-ink-muted",
                )}
              >
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ChartWithTable({
  children,
  columns,
  rows,
  caption,
}: {
  children: React.ReactNode;
  columns: string[];
  rows: (string | number)[][];
  caption: string;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div>
      {children}
      <details
        className="mt-3"
        open={open}
        onToggle={(event) => setOpen((event.target as HTMLDetailsElement).open)}
      >
        <summary className="label cursor-pointer hover:text-ink-muted">
          <Table2 size={15} aria-hidden />
          {open ? "Hide" : "Show"} the numbers
        </summary>
        <div className="mt-2 overflow-x-auto">
          <DataTable columns={columns} rows={rows} caption={caption} />
        </div>
      </details>
    </div>
  );
}

export function useFormatters() {
  return useMemo(
    () => ({
      percent: (value: number, digits = 0) =>
        `${(value * 100).toFixed(digits)}%`,
      money: (value: number) => (value === 0 ? "$0" : `$${value.toFixed(2)}`),
      count: (value: number) => value.toLocaleString(),
    }),
    [],
  );
}
