import type { ReactNode } from "react";
import {
  GraduationCap,
  Plus,
  RotateCcw,
  Scale,
  type LucideIcon,
} from "lucide-react";
import { Icon } from "@/components/icon";
import {
  defaultBands,
  gradeBands,
  type Band,
  type Rubric,
} from "@/lib/rubric-builder";
import { Button, Field, SelectInput, TextArea, TextInput } from "./form";

export function Tool({
  label,
  icon,
  onClick,
  disabled,
}: {
  label: string;
  icon: string;
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      disabled={disabled}
      onClick={onClick}
      className="inline-grid size-9 shrink-0 place-items-center rounded-lg text-ink-muted hover:bg-surface-sunken hover:text-ink disabled:opacity-30"
    >
      <Icon name={icon} size={16} />
    </button>
  );
}

export function ValueField({
  label,
  value,
  onChange,
  percent = false,
  max,
  hint,
}: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  percent?: boolean;
  max?: number;
  hint?: string;
}) {
  const shown = percent ? Number((value * 100).toFixed(6)) : value;
  return (
    <Field label={label} hint={hint}>
      {(props) => (
        <TextInput
          {...props}
          type="number"
          step="any"
          min={0}
          max={max}
          inputMode="decimal"
          value={Number.isFinite(shown) ? shown : ""}
          onChange={(event) =>
            onChange(event.target.valueAsNumber / (percent ? 100 : 1))
          }
          className="tabular-nums"
        />
      )}
    </Field>
  );
}

export function StringField({
  label,
  value,
  onChange,
  hint,
  placeholder,
  maxLength,
  rows,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  placeholder?: string;
  maxLength?: number;
  rows?: number;
  disabled?: boolean;
}) {
  return (
    <Field label={label} hint={hint}>
      {(props) =>
        rows ? (
          <TextArea
            {...props}
            rows={rows}
            value={value}
            placeholder={placeholder}
            onChange={(e) => onChange(e.target.value)}
          />
        ) : (
          <TextInput
            {...props}
            value={value}
            placeholder={placeholder}
            disabled={disabled}
            maxLength={maxLength}
            onChange={(e) => onChange(e.target.value)}
          />
        )
      }
    </Field>
  );
}

export function Choice({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Record<string, string>;
}) {
  return (
    <Field label={label}>
      {(props) => (
        <SelectInput
          {...props}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        >
          {Object.entries(options).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </SelectInput>
      )}
    </Field>
  );
}

export function Disclosure({
  title,
  note,
  icon: Glyph,
  initiallyOpen,
  children,
}: {
  title: string;
  note?: ReactNode;
  icon?: LucideIcon;
  initiallyOpen?: boolean;
  children: ReactNode;
}) {
  return (
    <details
      open={initiallyOpen}
      className="disclosure-row border-t border-line"
    >
      <summary>
        {Glyph && (
          <Glyph size={17} aria-hidden className="shrink-0 text-ink-muted" />
        )}
        <span className="disclosure-heading">
          <span>{title}</span>
          {note && <span className="disclosure-note">{note}</span>}
        </span>
      </summary>
      <div className="disclosure-body space-y-4">{children}</div>
    </details>
  );
}

const judging: Record<string, string> = {
  balanced: "Balanced",
  educational: "Educational",
  strict: "Strict",
  exam: "Exam",
  industry: "Industry",
  recruiter: "Recruiter",
};
const voting = {
  weighted: "Weighted by reliability",
  confidence_weighted: "Weighted by confidence",
  mean: "Mean",
  median: "Median",
  majority: "Majority vote",
  trimmed_mean: "Trimmed mean",
};

export function ScoringSettings({
  draft,
  change,
}: {
  draft: Rubric;
  change: (fields: Partial<Rubric>) => void;
}) {
  const bands = gradeBands(draft);
  const update = (index: number, value: Band) =>
    change({ grade_bands: bands.map((row, i) => (i === index ? value : row)) });
  return (
    <>
      <Disclosure
        title="Judging & review"
        icon={Scale}
        note={judging[draft.judge_mode]}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <Choice
            label="Judging style"
            value={draft.judge_mode}
            options={judging}
            onChange={(judge_mode) => change({ judge_mode })}
          />
          <Choice
            label="Combine judge scores"
            value={draft.voting_strategy}
            options={voting}
            onChange={(voting_strategy) => change({ voting_strategy })}
          />
          <ValueField
            label="Review below confidence (%)"
            value={draft.review_confidence_threshold}
            percent
            max={100}
            onChange={(review_confidence_threshold) =>
              change({ review_confidence_threshold })
            }
          />
          <ValueField
            label="Review above disagreement (%)"
            value={draft.review_disagreement_threshold}
            percent
            max={100}
            onChange={(review_disagreement_threshold) =>
              change({ review_disagreement_threshold })
            }
          />
        </div>
      </Disclosure>
      <Disclosure
        title="Grade scale"
        icon={GraduationCap}
        note={bands.length ? bands.length + " grades" : "Default · A to F"}
      >
        <p className="text-xs leading-relaxed text-ink-muted">
          {bands.length
            ? "List grades from highest to lowest. The last grade covers all remaining scores."
            : "The default minimums are 90% for A, 80% for B, 70% for C and 60% for D."}
        </p>
        {bands.map(([label, min], index) => (
          <div
            key={index}
            className="grid grid-cols-[1fr_1fr_auto] items-end gap-2"
          >
            <StringField
              label={"Grade " + (index + 1)}
              value={label}
              onChange={(name) => update(index, [name, min])}
            />
            <ValueField
              label="Minimum (%)"
              value={min}
              percent
              max={100}
              onChange={(n) => update(index, [label, n])}
            />
            <Tool
              icon="trash"
              label={"Remove grade " + (index + 1)}
              onClick={() =>
                change({ grade_bands: bands.filter((_, i) => i !== index) })
              }
            />
          </div>
        ))}
        <div className="flex flex-wrap gap-2">
          {bands.length ? (
            <>
              <Button
                onClick={() => {
                  const last = bands.length - 1;
                  if (bands[last][1] > 0) {
                    change({ grade_bands: [...bands, ["", 0]] });
                    return;
                  }
                  const midpoint = (bands[last - 1]?.[1] ?? 1) / 2;
                  change({
                    grade_bands: [
                      ...bands.slice(0, last),
                      ["", midpoint],
                      bands[last],
                    ],
                  });
                }}
              >
                <Plus size={15} aria-hidden /> Add grade
              </Button>
              <Button onClick={() => change({ grade_bands: [] })}>
                <RotateCcw size={15} aria-hidden /> Use default scale
              </Button>
            </>
          ) : (
            <Button onClick={() => change({ grade_bands: defaultBands })}>
              Customize scale
            </Button>
          )}
        </div>
      </Disclosure>
    </>
  );
}
