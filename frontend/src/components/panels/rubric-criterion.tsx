import { useState } from "react";
import {
  Braces,
  ChartPie,
  FileText,
  Info,
  ListChecks,
  ListOrdered,
  MessageSquareText,
  RotateCcw,
} from "lucide-react";
import { Legend, StackedBar, modalityColor } from "@/components/charts";
import { Icon } from "@/components/icon";
import {
  checkTypes,
  defaultWeights,
  evidenceShares,
  levelText,
  modalities,
  newCheck,
  parseConfig,
  type Check,
  type Criterion,
} from "@/lib/rubric-builder";
import { Button, Field, TextArea, Toggle } from "./form";
import {
  Choice,
  Disclosure,
  StringField,
  Tool,
  ValueField,
} from "./rubric-fields";

const kinds: Record<string, string> = {
  source_code: "Source code",
  notebook: "Notebook",
  pdf: "PDF",
  markdown: "Markdown",
  document: "Document",
  slides: "Slides",
  spreadsheet: "Spreadsheet",
  image: "Image",
  video: "Video",
  audio: "Audio",
  archive: "Archive",
  repository: "Repository",
  website: "Website",
  figma: "Figma",
  mobile_app: "Mobile app",
  cad: "CAD",
  model_3d: "3D model",
  dataset: "Dataset",
  config: "Config",
  unknown: "Unknown",
};

export function EvidenceBar({ row }: { row: Criterion }) {
  const segments = evidenceShares(row).map(({ key, label, value }) => ({
    key,
    value,
    color: modalityColor(key),
    label: label + " " + Math.round(value * 100) + "%",
  }));
  return (
    <div className="space-y-2">
      <StackedBar segments={segments} height={9} showLabels={false} />
      <Legend items={segments} />
    </div>
  );
}

function CheckEditor({
  check,
  criterionKey,
  change,
  remove,
}: {
  check: Check;
  criterionKey: string;
  change: (fields: Partial<Check>) => void;
  remove: () => void;
}) {
  const { config, configText, check_type: type } = check;
  const valid = configText === undefined || Boolean(parseConfig(configText));
  const patch = (fields: Check["config"]) =>
    change({ config: { ...config, ...fields }, configText: undefined });
  const operator = String(config.operator ?? "eq");
  return (
    <section className="space-y-4 border-s-2 border-accent/35 ps-4">
      <div className="flex items-center justify-between gap-2 text-sm font-medium">
        <span>{checkTypes[type]} check</span>
        <Tool
          icon="trash"
          label={"Remove check " + check.key}
          onClick={remove}
        />
      </div>
      {(type === "metric" || type === "rule") && (
        <p className="flex gap-2 text-[13px] leading-relaxed text-ink-muted">
          <Info size={16} aria-hidden className="mt-0.5 shrink-0 text-accent" />
          {type === "metric"
            ? "This comparison is saved with the rubric. The grader does not evaluate it automatically."
            : "This rule is saved with the rubric. A worker must report the result for it to affect scoring."}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <StringField
          label="Check title"
          maxLength={255}
          value={check.title}
          placeholder="Optional"
          onChange={(title) => change({ title })}
        />
        <StringField
          label="Check key"
          maxLength={128}
          value={check.key}
          onChange={(key) => change({ key })}
        />
      </div>
      <fieldset disabled={!valid} className="min-w-0">
        {type === "judge" && (
          <Toggle
            label="Let judges run the submission"
            checked={!!config.agentic}
            hint="Requires an agentic judging panel in your workspace."
            onChange={(agentic) => patch({ agentic })}
          />
        )}
        {type === "worker" && (
          <StringField
            label="Worker name"
            value={String(config.worker ?? "")}
            placeholder="sandbox.tests"
            onChange={(worker) => patch({ worker })}
          />
        )}
        {type === "metric" && (
          <div className="grid gap-3 sm:grid-cols-3">
            <StringField
              label="Evidence key"
              value={String(config.evidence_key ?? "")}
              onChange={(evidence_key) => patch({ evidence_key })}
            />
            <Choice
              label="Comparison"
              value={operator}
              options={{
                [operator]: operator,
                eq: "Equals",
                ne: "Does not equal",
                gt: "Above",
                gte: "At least",
                lt: "Below",
                lte: "At most",
                exists: "Exists",
                contains: "Contains",
              }}
              onChange={(next) => patch({ operator: next })}
            />
            <StringField
              label="Expected value"
              value={
                typeof config.value === "string"
                  ? config.value
                  : (JSON.stringify(config.value) ?? "")
              }
              onChange={(value) => {
                try {
                  patch({ value: JSON.parse(value) });
                } catch {
                  patch({ value });
                }
              }}
            />
          </div>
        )}
      </fieldset>
      <p className="text-xs leading-relaxed text-ink-muted">
        Bonuses, penalties and blocking require a pass or violation from a
        worker with an evidence key starting with{" "}
        <code className="text-ink">
          {criterionKey}.{check.key}
        </code>
        .
      </p>
      <div className="grid grid-cols-2 gap-3">
        <ValueField
          label="Penalty (pts)"
          value={check.penalty ?? 0}
          onChange={(penalty) => change({ penalty })}
        />
        <ValueField
          label="Bonus (pts)"
          value={check.bonus ?? 0}
          onChange={(bonus) => change({ bonus })}
        />
      </div>
      <Toggle
        label="Blocking check"
        checked={check.is_blocking}
        onChange={(is_blocking) => change({ is_blocking })}
      />
      <Disclosure
        title={type === "rule" ? "Rule definition" : "Advanced configuration"}
        icon={Braces}
        note={valid ? "JSON" : "Invalid JSON"}
      >
        <ValueField
          label="Check weight"
          hint="Stored for workers that use this value. Set evidence weights to change the score mix."
          value={check.weight}
          onChange={(weight) => change({ weight })}
        />
        <Field
          label="Check configuration"
          errors={valid ? [] : ["Enter a JSON object surrounded by braces."]}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={6}
              spellCheck={false}
              className="font-mono"
              value={configText ?? JSON.stringify(config, null, 2)}
              onChange={(e) =>
                change({
                  configText: e.target.value,
                  config: parseConfig(e.target.value) ?? config,
                })
              }
            />
          )}
        </Field>
      </Disclosure>
    </section>
  );
}

export function CriterionEditor({
  row,
  change,
}: {
  row: Criterion;
  change: (fields: Partial<Criterion>) => void;
}) {
  const [type, setType] = useState("judge");
  const {
    applies_to_kinds: selected,
    checks = [],
    score_anchors: levels,
  } = row;
  const weights = Object.keys(row.modality_weights).length
    ? row.modality_weights
    : defaultWeights;
  const updateLevel = (
    index: number,
    fields: Partial<Criterion["score_anchors"][number]>,
  ) =>
    change({
      score_anchors: levels.map((level, i) =>
        i === index ? { ...level, ...fields } : level,
      ),
    });
  return (
    <div className="space-y-4 px-4 pb-1 pt-1 sm:px-6">
      <div className="grid gap-3 sm:grid-cols-[1fr_9rem]">
        <StringField
          label="Criterion name"
          value={row.title}
          maxLength={255}
          placeholder="e.g. Use of evidence"
          onChange={(title) => change({ title })}
        />
        <ValueField
          label="Points"
          value={row.weight}
          onChange={(weight) => change({ weight })}
        />
      </div>
      <StringField
        label="What earns these points?"
        rows={2}
        value={row.description}
        placeholder="Describe the specific skills or evidence you want to see."
        onChange={(description) => change({ description })}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <Choice
          label="Requirement"
          value={
            row.is_critical
              ? "critical"
              : row.is_optional
                ? "optional"
                : "required"
          }
          options={{
            required: "Required",
            critical: "Critical · caps grade on failure",
            optional: "Optional · can be skipped",
          }}
          onChange={(value) =>
            change({
              is_critical: value === "critical",
              is_optional: value === "optional",
            })
          }
        />
        <StringField
          label="Evidence key"
          hint="Keep this key stable if tests reference it."
          value={row.key}
          maxLength={128}
          onChange={(key) => change({ key })}
        />
      </div>
      <div>
        <Disclosure
          title="Scoring levels"
          icon={ListOrdered}
          note={
            levels.length
              ? levels.length + (levels.length === 1 ? " level" : " levels")
              : "Add examples"
          }
        >
          <p className="text-xs text-ink-muted">
            Describe sample answers and the points each would earn. Judges use
            these as scoring examples.
          </p>
          {levels.map((level, i) => (
            <div
              key={i}
              className="grid grid-cols-[5.5rem_1fr_auto] items-start gap-2"
            >
              <ValueField
                label="Score"
                value={level.score}
                max={row.weight}
                onChange={(score) => updateLevel(i, { score })}
              />
              <StringField
                label={"Level " + (i + 1)}
                value={levelText(level)}
                rows={2}
                placeholder="What does work at this level look like?"
                onChange={(rationale) => updateLevel(i, { rationale })}
              />
              <div className="pt-5">
                <Tool
                  icon="trash"
                  label={"Remove level " + (i + 1)}
                  onClick={() =>
                    change({
                      score_anchors: levels.filter((_, index) => index !== i),
                    })
                  }
                />
              </div>
            </div>
          ))}
          <Button
            onClick={() =>
              change({
                score_anchors: [
                  ...levels,
                  { score: levels.length ? 0 : row.weight, rationale: "" },
                ],
              })
            }
          >
            <Icon name="plus" size={15} /> Add level
          </Button>
        </Disclosure>
        <Disclosure
          title="Evidence weights"
          icon={ChartPie}
          note={
            evidenceShares(row).length === 1
              ? evidenceShares(row)[0].label
              : evidenceShares(row).length + " sources"
          }
        >
          <p className="text-[13px] leading-relaxed text-ink-muted">
            Use relative weights. Two sources set to 50 each contribute equally.
            Setting every weight to zero restores the default mix.
          </p>
          <EvidenceBar row={row} />
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {Object.entries(modalities).map(([name, label]) => (
              <ValueField
                key={name}
                label={label}
                value={weights[name] ?? 0}
                percent
                onChange={(value) =>
                  change({ modality_weights: { ...weights, [name]: value } })
                }
              />
            ))}
          </div>
          <Button onClick={() => change({ modality_weights: {} })}>
            <RotateCcw aria-hidden size={15} /> Use default weights
          </Button>
        </Disclosure>
        <Disclosure
          title="Checks"
          icon={ListChecks}
          note={checks.length ? checks.length + " configured" : "None"}
        >
          {checks.map((check, index) => (
            <CheckEditor
              key={check.id}
              criterionKey={row.key}
              check={check}
              change={(fields) =>
                change({
                  checks: checks.map((item, i) =>
                    index === i ? { ...item, ...fields } : item,
                  ),
                })
              }
              remove={() =>
                change({ checks: checks.filter((_, i) => i !== index) })
              }
            />
          ))}
          <div className="flex flex-wrap items-end gap-2">
            <Choice
              label="New check"
              value={type}
              onChange={setType}
              options={checkTypes}
            />
            <Button
              onClick={() =>
                change({
                  checks: [
                    ...checks,
                    newCheck(
                      type,
                      checks.map((item) => item.key),
                    ),
                  ],
                })
              }
            >
              <Icon name="plus" size={15} /> Add check
            </Button>
          </div>
        </Disclosure>
        <Disclosure
          title="Judge instructions"
          icon={MessageSquareText}
          note={row.judge_prompt && "Custom"}
        >
          <StringField
            label="Additional instructions"
            rows={4}
            value={row.judge_prompt}
            placeholder="What should judges look for or ignore?"
            onChange={(judge_prompt) => change({ judge_prompt })}
          />
        </Disclosure>
        <Disclosure
          title="File types"
          icon={FileText}
          note={selected.length ? selected.length + " selected" : "All types"}
        >
          <div className="flex flex-wrap items-center justify-between gap-2 text-[13px] text-ink-muted">
            <p>Leave all boxes clear to include every file type.</p>
            {selected.length > 0 && (
              <button
                type="button"
                className="font-medium text-accent hover:underline"
                onClick={() => change({ applies_to_kinds: [] })}
              >
                Clear selection
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {Object.entries(kinds).map(([key, name]) => (
              <Toggle
                key={key}
                label={name}
                checked={selected.includes(key)}
                onChange={(checked) =>
                  change({
                    applies_to_kinds: checked
                      ? [...selected, key]
                      : selected.filter((item) => item !== key),
                  })
                }
              />
            ))}
          </div>
        </Disclosure>
      </div>
    </div>
  );
}
