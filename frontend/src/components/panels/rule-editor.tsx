"use client";

import { useMemo, useState } from "react";
import { Icon } from "@/components/icon";
import { useSettingsList } from "@/lib/use-settings-list";

import { Card, Empty } from "@/components/primitives";
import {
  Button,
  Field,
  FormErrors,
  SaveRow,
  TextArea,
  TextInput,
  Toggle,
  fieldErrors,
  useWrite,
} from "@/components/panels/form";
import { request } from "@/lib/api";
import {
  factsReferencedBy,
  write,
  type RuleOutcome,
  type RuleSetRow,
} from "@/lib/panels";

export function RuleSetEditor({
  ruleSet,
  onChanged,
  readOnly = false,
}: {
  readOnly?: boolean;
  ruleSet: RuleSetRow | null;
  onChanged: (next: RuleSetRow | null) => void;
}) {
  const [slug, setSlug] = useState(ruleSet?.slug ?? "");
  const [title, setTitle] = useState(ruleSet?.title ?? "");
  const [description, setDescription] = useState(ruleSet?.description ?? "");
  const [source, setSource] = useState(ruleSet?.source ?? STARTER);
  const [active, setActive] = useState(ruleSet?.is_active ?? true);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const { saving, error, savedAt, run } = useWrite();

  async function save() {
    const body = {
      slug: slug.trim(),
      title: title.trim(),
      description,
      source,
      is_active: active,
    };
    const result = ruleSet
      ? await run(() => write.updateRuleSet(ruleSet.id, body))
      : await run(() => write.createRuleSet(body));
    if (result) onChanged(result);
  }

  async function remove() {
    if (!ruleSet) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    const done = await run(() => write.deleteRuleSet(ruleSet.id));
    if (done !== null) onChanged(null);
  }

  return (
    <div className="min-w-0 space-y-4">
      <Card
        title={ruleSet ? `${ruleSet.slug}@${ruleSet.version}` : "New rule set"}
        subtitle={
          ruleSet
            ? `${ruleSet.rule_count} rule${ruleSet.rule_count === 1 ? "" : "s"} compiled${
                ruleSet.is_active ? "" : " · inactive"
              }`
            : "Write the checks below and try them on sample facts before saving."
        }
      >
        <fieldset
          className="min-w-0 space-y-4"
          aria-label="Rule set details"
          disabled={readOnly || saving}
        >
          <FormErrors error={error} />

          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Slug" errors={fieldErrors(error, "slug")}>
              {(props) => (
                <TextInput
                  {...props}
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                  placeholder="baseline"
                />
              )}
            </Field>
            <Field label="Title" errors={fieldErrors(error, "title")}>
              {(props) => (
                <TextInput
                  {...props}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                />
              )}
            </Field>
            <div className="flex items-end pb-1.5">
              <Toggle
                label="Active"
                checked={active}
                onChange={setActive}
                hint="Inactive sets compile but never run."
              />
            </div>
          </div>

          <Field label="Description" errors={fieldErrors(error, "description")}>
            {(props) => (
              <TextInput
                {...props}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
              />
            )}
          </Field>

          <Field
            label="Rules"
            hint="Write YAML below. Dry run evaluates the current draft, including unsaved changes."
            errors={fieldErrors(error, "source")}
          >
            {(props) => (
              <TextArea
                {...props}
                rows={16}
                spellCheck={false}
                value={source}
                onChange={(event) => setSource(event.target.value)}
                className="font-mono text-xs leading-relaxed"
              />
            )}
          </Field>

          {!readOnly && (
            <SaveRow
              saving={saving}
              savedAt={savedAt}
              onSave={save}
              onDelete={ruleSet ? remove : undefined}
              saveLabel={ruleSet ? "Save rules" : "Create rule set"}
              deleteLabel={confirmDelete ? "Delete for good" : "Delete"}
              disabled={!slug.trim() || !title.trim() || !source.trim()}
            />
          )}
          {confirmDelete && (
            <p className="text-xs text-bad">
              Press delete again to remove this rule set. Grades already given
              under it keep the evidence the rules produced.
            </p>
          )}
        </fieldset>
      </Card>
      <DryRunConsole ruleSet={ruleSet} source={source} />
    </div>
  );
}

export function DryRunConsole({
  ruleSet,
  source = ruleSet?.source ?? "",
}: {
  ruleSet: RuleSetRow | null;
  source?: string;
}) {
  const referenced = useMemo(() => factsReferencedBy(source), [source]);
  const [facts, setFacts] = useState(() =>
    JSON.stringify(seedFacts(referenced), null, 2),
  );
  const [lastRun, setLastRun] = useState<{
    source: string;
    results: RuleOutcome[];
  } | null>(null);
  const results = lastRun?.source === source ? lastRun.results : null;
  const [parseError, setParseError] = useState<string | null>(null);
  const { saving, error, run, reset } = useWrite();

  function updateFacts(value: string) {
    setFacts(value);
    reset();
    setParseError(null);
    setLastRun(null);
  }

  async function evaluate() {
    setLastRun(null);
    reset();
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(facts) as Record<string, unknown>;
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Use a JSON object with one value per fact.");
      }
    } catch (caught) {
      setParseError(
        caught instanceof Error ? caught.message : "That is not JSON.",
      );
      return;
    }
    setParseError(null);
    const response = await run(() =>
      ruleSet && source === ruleSet.source
        ? write.dryRunRules(ruleSet.id, parsed)
        : request<{ results: RuleOutcome[] }>("/rule-sets/preview/", {
            method: "POST",
            body: JSON.stringify({ source, facts: parsed }),
          }),
    );
    if (response) setLastRun({ source, results: response.results });
  }

  return (
    <Card
      title="Dry run"
      subtitle={
        source === ruleSet?.source
          ? "Check the saved rules against sample facts. Grades stay unchanged."
          : "Check your draft with sample facts before saving. Grades stay unchanged."
      }
    >
      <div className="space-y-4">
        <FormErrors error={error} />
        {parseError && (
          <p role="alert" className="text-sm text-bad">
            {parseError}
          </p>
        )}

        <Field
          label="Facts"
          hint={
            referenced.length > 0
              ? `Seeded from the ${referenced.length} facts these rules read.`
              : "Enter a JSON object with values for the facts your rules use."
          }
        >
          {(props) => (
            <TextArea
              {...props}
              rows={10}
              spellCheck={false}
              value={facts}
              readOnly={saving}
              onChange={(event) => updateFacts(event.target.value)}
              className="font-mono text-xs"
            />
          )}
        </Field>

        <div className="flex flex-wrap gap-2">
          <Button
            tone="primary"
            onClick={evaluate}
            disabled={saving || !source.trim()}
          >
            <Icon name="runs" size={15} />
            {saving ? "Evaluating…" : "Run the rules"}
          </Button>
          <Button
            disabled={saving}
            onClick={() =>
              updateFacts(JSON.stringify(seedFacts(referenced), null, 2))
            }
          >
            <Icon name="undo" size={15} /> Reset sample facts
          </Button>
        </div>

        {results === null ? null : results.length === 0 ? (
          <Empty>This rule set compiled to no rules.</Empty>
        ) : (
          <ul className="divide-y divide-line">
            {results.map((outcome) => (
              <li key={outcome.id} className="flex items-start gap-3 py-2">
                <span
                  className={
                    !outcome.applicable
                      ? "rounded-md bg-surface-sunken px-1.5 py-0.5 text-[10px] uppercase text-ink-faint"
                      : outcome.passed
                        ? "rounded-md bg-ok-soft px-1.5 py-0.5 text-[10px] uppercase text-ok"
                        : "rounded-md bg-bad-soft px-1.5 py-0.5 text-[10px] uppercase text-bad"
                  }
                >
                  {!outcome.applicable
                    ? "not applicable"
                    : outcome.passed
                      ? "passed"
                      : "failed"}
                </span>
                <div className="min-w-0 flex-1">
                  <code className="font-mono text-xs text-ink">
                    {outcome.id}
                  </code>
                  <p className="mt-0.5 text-sm text-ink-muted">
                    {outcome.message}
                  </p>
                  {Object.keys(outcome.detail ?? {}).length > 0 && (
                    <p className="mt-0.5 font-mono text-[11px] text-ink-faint">
                      {JSON.stringify(outcome.detail)}
                    </p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

export function useRuleSets() {
  return useSettingsList<RuleSetRow>("/rule-sets/");
}

function seedFacts(names: string[]): Record<string, unknown> {
  const facts: Record<string, unknown> = {};
  for (const name of names) {
    if (/filenames|files|list|kinds|languages/.test(name)) {
      facts[name] = ["README.md", "main.py"];
    } else if (/count|length|size|lines|depth|score/.test(name)) {
      facts[name] = 10;
    } else if (/coverage|ratio|density|rate|confidence/.test(name)) {
      facts[name] = 0.5;
    } else if (/passed|valid|present|has_|is_/.test(name)) {
      facts[name] = true;
    } else {
      facts[name] = "";
    }
  }
  return facts;
}

const STARTER = `# Check that the submission includes a README.
- id: readme_present
  criterion: documentation
  severity: high
  assert:
    - {fact: submission.filenames, contains: README.md}
  message: "The submission has no README."
  success_message: "A README is present."
`;
