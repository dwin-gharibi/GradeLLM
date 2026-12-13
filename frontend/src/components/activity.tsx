"use client";

import { useState } from "react";
import {
  CalendarDays,
  ChartColumn,
  ChartLine,
  ClipboardCheck,
  Gauge,
  TrendingUp,
  UserRoundSearch,
  Wallet,
} from "lucide-react";
import { ChartWithTable, TimeSeries, dayLabel } from "./charts";
import { Card } from "./primitives";
import type { DailyPoint } from "@/lib/api";
import styles from "./charts.module.css";

const metrics = {
  runs: { label: "Grading runs", icon: ClipboardCheck },
  escalated: { label: "Escalated", icon: UserRoundSearch },
  cost_usd: { label: "Model spend", icon: Wallet },
  mean_confidence: { label: "Confidence", icon: Gauge },
};

type Metric = keyof typeof metrics;
const choices = Object.keys(metrics) as Metric[];

function display(metric: Metric, n: number) {
  if (metric === "mean_confidence") return `${+(n * 100).toFixed(1)}%`;
  if (metric === "cost_usd") {
    if (n > 0 && n < 0.000001) return "<$0.000001";
    return n.toLocaleString(undefined, {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: 2,
      maximumFractionDigits: n < 1 ? 6 : 2,
    });
  }
  return n.toLocaleString();
}

export default function Activity({
  daily,
  days,
  change,
}: {
  daily: DailyPoint[];
  days: number;
  change: (d: number) => void;
}) {
  const [metric, setMetric] = useState<Metric>("runs");
  const [chart, setChart] = useState<"bars" | "line" | null>(null);
  const confidence = metric === "mean_confidence";
  const view = chart ?? (confidence ? "line" : "bars");
  const label = metrics[metric].label;
  const format = (value: number) => display(metric, value);
  const points = daily.slice(-days).map((row) => ({
    label: row.date,
    value: row[metric],
  }));
  const observed = points.filter(
    (point): point is { label: string; value: number } => point.value !== null,
  );
  const latest = observed.at(-1);
  const total = observed.reduce((sum, point) => sum + point.value, 0);
  const peak = observed.reduce<typeof latest>(
    (best, point) => (!best || point.value > best.value ? point : best),
    undefined,
  );
  const hasActivity = !!peak && peak.value > 0;
  return (
    <Card
      title="Grading activity"
      action={
        <div className="relative">
          <CalendarDays
            size={15}
            aria-hidden
            className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
          />
          <select
            className="min-h-9 max-w-full rounded-lg border border-line-strong bg-surface pe-2 ps-9 text-[13px]"
            aria-label="Activity period"
            value={days}
            onChange={(e) => change(Number(e.target.value))}
          >
            {[7, 14, 30].map((n) => (
              <option key={n} value={n}>
                Last {n} days
              </option>
            ))}
          </select>
        </div>
      }
    >
      <div className={styles.activity}>
        <div
          role="group"
          aria-label="Activity metric"
          className={styles.metrics}
        >
          {choices.map((key) => {
            const { icon: Icon, label: title } = metrics[key];
            return (
              <button
                key={key}
                type="button"
                aria-pressed={metric === key}
                onClick={() => setMetric(key)}
              >
                <Icon size={16} aria-hidden />
                {title}
              </button>
            );
          })}
        </div>
        {hasActivity && latest && (
          <div className="my-5 flex flex-wrap items-center gap-x-6 gap-y-3">
            <div
              className="flex flex-wrap items-baseline gap-x-2 gap-y-1"
              aria-live="polite"
            >
              <strong className="text-2xl font-semibold tracking-tight tabular-nums">
                {format(confidence ? latest.value : total)}
              </strong>
              <span className="text-[13px] text-ink-muted">
                {confidence
                  ? "Latest · " + dayLabel(latest.label)
                  : label + " · " + points.length + " days"}
              </span>
            </div>
            <span className="inline-flex items-center gap-1.5 text-xs text-ink-muted">
              <TrendingUp size={16} aria-hidden />
              Peak{" "}
              <b className="font-semibold text-ink">
                {format(peak.value)}
              </b>· {dayLabel(peak.label)}
            </span>
            <div
              role="group"
              aria-label="Chart style"
              className={styles.switcher}
            >
              {(["bars", "line"] as const).map((type) => {
                const Icon = type === "bars" ? ChartColumn : ChartLine;
                const name = type === "bars" ? "Bar chart" : "Line chart";
                return (
                  <button
                    key={type}
                    type="button"
                    title={name}
                    aria-label={name}
                    aria-pressed={view === type}
                    onClick={() => setChart(type)}
                  >
                    <Icon size={17} aria-hidden />
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <ChartWithTable
          columns={["Date", label]}
          rows={points.map((point) => [
            point.label,
            point.value === null ? "—" : format(point.value),
          ])}
          caption={label + " per day"}
        >
          <TimeSeries
            key={metric + days}
            name={label}
            points={points}
            format={format}
            scale={
              confidence
                ? "fraction"
                : metric === "cost_usd"
                  ? "decimal"
                  : "integer"
            }
            view={view}
            height={184}
            area={!confidence}
          />
        </ChartWithTable>
      </div>
    </Card>
  );
}
