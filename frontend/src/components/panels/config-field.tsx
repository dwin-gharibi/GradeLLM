"use client";

import clsx from "clsx";
import { useId, useState } from "react";
import { Icon } from "@/components/icon";
import { SelectInput, TextArea, TextInput } from "@/components/panels/form";
import type { FieldSchema, Layer } from "@/lib/configuration";

type ControlProps = {
  schema?: FieldSchema;
  unit?: string;
  detailed?: boolean;
  placeholder?: string;
  value: unknown;
  onChange: (value: unknown) => void;
  error?: string;
  disabled?: boolean;
};

export function ConfigField({
  schema,
  path,
  label,
  source,
  inherited,
  previous,
  overridden,
  clearing,
  dirty,
  onClear,
  onUndo,
  detailed,
  ...props
}: ControlProps & {
  path: string;
  label: string;
  source: Layer;
  inherited: string;
  previous: string;
  overridden: boolean;
  clearing: boolean;
  dirty: boolean;
  onClear: () => void;
  onUndo: () => void;
}) {
  const id = useId();
  const list = Array.isArray(props.value);
  const minimum = schema?.minimum;
  const maximum = schema?.maximum;
  const range =
    minimum != null && maximum != null
      ? minimum.toLocaleString() + " – " + maximum.toLocaleString()
      : minimum != null
        ? "Min " + minimum.toLocaleString()
        : maximum != null
          ? "Max " + maximum.toLocaleString()
          : null;
  const origin = overridden
    ? source === "assignment"
      ? "set by the assignment"
      : "set here"
    : source === "tenant"
      ? "workspace default"
      : "deployment default";

  return (
    <div
      id={"setting-" + path}
      className={clsx(
        "grid min-w-0 scroll-mt-24 items-center gap-3 px-4 py-4 [overflow-wrap:anywhere] sm:px-5",
        !list && "md:grid-cols-[minmax(0,1fr)_minmax(11rem,35%)] md:gap-x-6",
        props.error ? "bg-bad-soft/40" : dirty && "bg-accent-soft/50",
      )}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
          {list && schema?.choices ? (
            <span
              id={id + "-label"}
              className="text-sm font-semibold text-ink first-letter:uppercase"
            >
              {label}
            </span>
          ) : (
            <label
              htmlFor={id}
              className="text-sm font-semibold text-ink first-letter:uppercase"
            >
              {label}
            </label>
          )}
          {(detailed || dirty || overridden || source === "tenant") && (
            <span
              className={clsx(
                "rounded-md px-1.5 py-0.5 text-xs",
                dirty
                  ? "font-medium text-accent"
                  : overridden
                    ? "bg-ok-soft text-ok"
                    : "bg-surface-muted text-ink-muted",
              )}
            >
              {clearing ? "Reverting to default" : dirty ? "Unsaved" : origin}
            </span>
          )}
        </div>
        {schema?.description && (
          <p
            id={id + "-hint"}
            className="mt-1 max-w-prose text-[13px] leading-relaxed text-ink-muted"
          >
            {schema.description}
          </p>
        )}
        <code
          hidden={!detailed && !props.error}
          className="mt-1 font-mono text-[11px] text-ink-muted"
        >
          {path}
        </code>
      </div>
      <div className="min-w-0">
        <Control
          {...props}
          schema={schema}
          id={id}
          label={label}
          range={range}
        />
        {range && (detailed || props.error) && (
          <p className="mt-1 text-xs tabular-nums text-ink-muted">{range}</p>
        )}
        {props.error && (
          <p id={id + "-error"} className="mt-1.5 text-xs font-medium text-bad">
            {props.error}
          </p>
        )}
      </div>
      {(dirty || overridden) && (
        <div className="col-span-full flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2 text-xs text-ink-muted">
          {dirty && (
            <>
              <span>Saved value · {previous}</span>
              <button
                type="button"
                disabled={props.disabled}
                onClick={onUndo}
                className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
              >
                <Icon name="undo" size={14} /> Undo edit
              </button>
            </>
          )}
          {overridden && !clearing && (
            <span className="inline-flex flex-wrap gap-x-1">
              <button
                type="button"
                onClick={onClear}
                disabled={props.disabled}
                className="font-medium text-accent hover:underline"
              >
                Use the inherited value instead
              </button>
              <span>({inherited})</span>
            </span>
          )}
        </div>
      )}
    </div>
  );
}

function Control({
  id,
  label,
  schema,
  unit,
  range,
  placeholder,
  value,
  onChange,
  disabled,
  error,
}: ControlProps & { id: string; label: string; range: string | null }) {
  const common = {
    id,
    disabled,
    "aria-label": label,
    "aria-invalid": Boolean(error),
    "aria-describedby":
      [
        schema?.description && id + "-hint",
        unit && id + "-unit",
        error && id + "-error",
      ]
        .filter(Boolean)
        .join(" ") || undefined,
  };
  if (schema?.enum) {
    const choices = Array.from(new Set([...schema.enum, String(value ?? "")]));
    return (
      <SelectInput
        {...common}
        value={String(value ?? "")}
        onChange={(event) => onChange(event.target.value)}
      >
        {choices.map((option) => (
          <option key={option} value={option}>
            {!option
              ? "Built-in lead"
              : schema.enum?.includes("")
                ? option
                : option[0].toUpperCase() +
                  option.slice(1).replaceAll("_", " ")}
            {!schema.enum?.includes(option) && " (unavailable)"}
          </option>
        ))}
      </SelectInput>
    );
  }
  if (typeof value === "boolean") {
    return (
      <div className="flex min-h-9 items-center gap-2 md:justify-end">
        <input
          {...common}
          type="checkbox"
          checked={value}
          onChange={(event) => onChange(event.target.checked)}
          className="h-6 w-10 cursor-pointer appearance-none rounded-full bg-ink-muted p-1 transition-colors before:block before:h-4 before:w-4 before:rounded-full before:bg-white before:shadow-sm before:transition-transform checked:bg-accent checked:before:translate-x-4 rtl:checked:before:-translate-x-4 disabled:cursor-wait disabled:opacity-60"
        />
        <span
          aria-hidden
          className="text-sm font-medium text-ink md:order-first"
        >
          {value ? "On" : "Off"}
        </span>
      </div>
    );
  }
  if (
    typeof value === "number" ||
    schema?.type === "integer" ||
    schema?.type === "number"
  ) {
    return (
      <div className="relative">
        <TextInput
          {...common}
          type="number"
          value={value == null ? "" : String(value)}
          min={schema?.minimum}
          max={schema?.maximum}
          title={range ?? undefined}
          placeholder={placeholder ?? "Not set"}
          step={schema?.type === "integer" ? 1 : "any"}
          onChange={(event) =>
            onChange(
              event.target.value === "" ? null : event.target.valueAsNumber,
            )
          }
          className={clsx("tabular-nums", unit && "!pe-[4.25rem]")}
        />
        {unit && (
          <span
            id={id + "-unit"}
            className="pointer-events-none absolute end-3 top-1/2 -translate-y-1/2 text-xs font-medium text-ink-muted"
          >
            {unit}
          </span>
        )}
      </div>
    );
  }
  if (Array.isArray(value)) {
    if (schema?.choices) {
      return (
        <Checklist
          {...common}
          choices={schema.choices}
          selected={value}
          onChange={onChange}
        />
      );
    }
    return (
      <TextArea
        {...common}
        rows={Math.min(8, Math.max(3, value.length + 1))}
        value={value.join("\n")}
        spellCheck={false}
        onChange={(event) =>
          onChange(event.target.value ? event.target.value.split("\n") : [])
        }
        onBlur={() => {
          if (value.includes("")) onChange(value.filter((line) => line !== ""));
        }}
        placeholder="One item per line"
        className="font-mono"
      />
    );
  }
  return (
    <TextInput
      {...common}
      value={String(value ?? "")}
      maxLength={schema?.maxLength}
      onChange={(event) => onChange(event.target.value)}
    />
  );
}

function Checklist({
  id,
  choices,
  selected,
  disabled,
  onChange,
  ...aria
}: {
  id: string;
  choices: string[];
  selected: string[];
  disabled?: boolean;
  onChange: (value: string[]) => void;
}) {
  const [query, setQuery] = useState("");
  const available = Array.from(new Set([...choices, ...selected]));
  const shown = available.filter((name) =>
    name.toLowerCase().includes(query.trim().toLowerCase()),
  );
  return (
    <div {...aria} id={id} role="group" aria-labelledby={id + "-label"}>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="flex-1 text-xs text-ink-muted">
          {selected.length ? selected.join(" · ") : "None selected"}
        </span>
        {selected.length > 0 && (
          <button
            type="button"
            className="text-xs font-medium text-accent hover:underline"
            onClick={() => onChange([])}
            disabled={disabled}
          >
            Clear selection
          </button>
        )}
      </div>
      {available.length > 10 && (
        <TextInput
          type="search"
          aria-label="Filter options"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Filter options"
          className="mb-1"
        />
      )}
      <div className="grid max-h-56 gap-1 overflow-y-auto p-1 sm:grid-cols-2 xl:grid-cols-3">
        {shown.map((name) => {
          const checked = selected.includes(name);
          return (
            <label
              key={name}
              className={clsx(
                "flex cursor-pointer items-center gap-2 rounded-md border px-2.5 py-2 text-[13px]",
                checked
                  ? "border-accent/40 bg-accent-soft"
                  : "border-line hover:bg-surface-muted",
              )}
            >
              <input
                type="checkbox"
                className="h-4 w-4 shrink-0 accent-[rgb(var(--accent))]"
                checked={checked}
                disabled={disabled}
                onChange={() =>
                  onChange(
                    checked
                      ? selected.filter((item) => item !== name)
                      : [...selected, name],
                  )
                }
              />
              {name}
              {!choices.includes(name) && " (unavailable)"}
            </label>
          );
        })}
        {!shown.length && (
          <p className="text-sm text-ink-muted">No options match.</p>
        )}
      </div>
    </div>
  );
}
