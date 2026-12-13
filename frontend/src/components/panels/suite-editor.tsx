"use client";

import { useState } from "react";
import clsx from "clsx";

import { Empty } from "@/components/primitives";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
  Toggle,
  fieldErrors,
} from "@/components/panels/form";
import { Dialog } from "@/components/ui/dialog";
import {
  api,
  type Assignment,
  type TestCatalogue,
  type TestCaseSpec,
  type TestSuite,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";

const REVALIDATE = [(key: string) => key.startsWith("/test-suites/")];

function blankCase(order: number): TestCaseSpec {
  return {
    key: "",
    title: "",
    command: "",
    stdin: "",
    expectation: "exit_code",
    expected: "",
    expected_exit_code: 0,
    timeout_s: 0,
    points: 1,
    is_blocking: false,
    hidden: false,
    is_active: true,
    order,
  };
}

export function SuiteEditor({
  initial,
  catalogue,
  assignments,
  onClose,
  onSaved,
  criteria,
}: {
  onSaved?: (suite: TestSuite) => void;
  criteria?: { key: string; title: string }[];
  initial: Partial<TestSuite>;
  catalogue: TestCatalogue;
  assignments: Assignment[];
  onClose: () => void;
}) {
  const editing = Boolean(initial.id);
  const [draft, setDraft] = useState<Partial<TestSuite>>({
    runtime: "shell",
    timeout_s: 120,
    weight: 1,
    is_active: true,
    stop_on_failure: false,
    cases: [],
    ...initial,
  });
  const [error, setError] = useState<unknown>(null);
  const action = useAction<TestSuite>();

  const cases = draft.cases ?? [];
  const points = cases
    .filter((one) => one.is_active)
    .reduce((total, one) => total + Number(one.points || 0), 0);

  function setCase(index: number, patch: Partial<TestCaseSpec>) {
    setDraft({
      ...draft,
      cases: cases.map((one, at) =>
        at === index ? { ...one, ...patch } : one,
      ),
    });
  }

  return (
    <Dialog
      open
      onClose={onClose}
      variant="sheet"
      size="lg"
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title={editing ? `Edit ${initial.title}` : "Define a test suite"}
      description={
        criteria
          ? "This creates a reusable suite for this assignment. Select cases to check the solution in a sandbox."
          : "Commands and the expected result of each one."
      }
      footer={
        <div className="flex items-center gap-2">
          <p className="me-auto text-[11.5px] text-ink-muted">
            {cases.length} case{cases.length === 1 ? "" : "s"} · {points} point
            {points === 1 ? "" : "s"}
          </p>
          <Button tone="quiet" onClick={onClose} disabled={action.busy}>
            Cancel
          </Button>
          <Button
            tone="primary"
            disabled={
              action.busy ||
              !draft.slug ||
              !draft.title ||
              Boolean(
                criteria &&
                (!cases.some((one) => one.is_active) || !draft.is_active),
              )
            }
            onClick={async () => {
              setError(null);
              const done = await action.run(
                () =>
                  editing
                    ? api.updateTestSuite(initial.id!, draft)
                    : api.createTestSuite(draft),
                {
                  success: editing ? "Saved." : "Suite defined.",
                  failure: editing
                    ? "Could not save it"
                    : "Could not define it",
                  revalidate: REVALIDATE,
                  onError: setError,
                },
              );
              if (done) {
                onSaved?.(done);
                onClose();
              }
            }}
          >
            {action.busy ? "Saving…" : editing ? "Save changes" : "Define"}
          </Button>
        </div>
      }
    >
      <div className="space-y-4">
        <FormErrors error={error} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" errors={fieldErrors(error, "title")}>
            {(props) => (
              <TextInput
                {...props}
                value={draft.title ?? ""}
                placeholder="Acceptance"
                onChange={(event) =>
                  setDraft({ ...draft, title: event.target.value })
                }
              />
            )}
          </Field>
          <Field
            label="Identifier"
            errors={fieldErrors(error, "slug")}
            hint="Appears in every evidence key this suite produces."
          >
            {(props) => (
              <TextInput
                {...props}
                value={draft.slug ?? ""}
                disabled={editing}
                placeholder="acceptance"
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    slug: event.target.value
                      .toLowerCase()
                      .replace(/[^a-z0-9-]+/g, "-"),
                  })
                }
              />
            )}
          </Field>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Assignment"
            errors={fieldErrors(error, "assignment")}
            hint="Which submissions this runs against."
          >
            {(props) => (
              <SelectInput
                {...props}
                value={draft.assignment ?? ""}
                disabled={Boolean(criteria)}
                onChange={(event) =>
                  setDraft({ ...draft, assignment: event.target.value || null })
                }
              >
                <option value="">Choose an assignment</option>
                {assignments.map((assignment) => (
                  <option key={assignment.id} value={assignment.id}>
                    {assignment.title}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          <Field
            label="Scores which criterion"
            errors={fieldErrors(error, "criterion_key")}
            hint="The rubric key these results count towards. Empty means they are recorded but score nothing."
          >
            {(props) =>
              criteria ? (
                <SelectInput
                  {...props}
                  value={draft.criterion_key ?? ""}
                  onChange={(event) =>
                    setDraft({ ...draft, criterion_key: event.target.value })
                  }
                >
                  <option value="">Evidence only</option>
                  {criteria.map((row) => (
                    <option key={row.key} value={row.key}>
                      {row.title}
                    </option>
                  ))}
                </SelectInput>
              ) : (
                <TextInput
                  {...props}
                  value={draft.criterion_key ?? ""}
                  placeholder="correctness"
                  onChange={(event) =>
                    setDraft({ ...draft, criterion_key: event.target.value })
                  }
                />
              )
            }
          </Field>
        </div>

        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Runtime">
            {(props) => (
              <SelectInput
                {...props}
                value={draft.runtime ?? "shell"}
                onChange={(event) =>
                  setDraft({ ...draft, runtime: event.target.value })
                }
              >
                {catalogue.runtimes.map((runtime) => (
                  <option key={runtime.name} value={runtime.name}>
                    {runtime.label}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
          <Field
            label="Working directory"
            hint="Relative to the submission root."
          >
            {(props) => (
              <TextInput
                {...props}
                value={draft.working_directory ?? ""}
                placeholder="src"
                onChange={(event) =>
                  setDraft({ ...draft, working_directory: event.target.value })
                }
              />
            )}
          </Field>
          <Field
            label="Timeout"
            errors={fieldErrors(error, "timeout_s")}
            hint={`Seconds, at most ${catalogue.limits.suite_timeout_s}.`}
          >
            {(props) => (
              <TextInput
                {...props}
                type="number"
                min={1}
                max={catalogue.limits.suite_timeout_s}
                value={String(draft.timeout_s ?? 120)}
                onChange={(event) =>
                  setDraft({ ...draft, timeout_s: Number(event.target.value) })
                }
              />
            )}
          </Field>
        </div>

        <Field
          label="Setup"
          errors={fieldErrors(error, "setup_command")}
          hint="Run once before the cases. If it fails, the cases are recorded as not-run rather than failed."
        >
          {(props) => (
            <TextInput
              {...props}
              value={draft.setup_command ?? ""}
              placeholder="pip install -r requirements.txt"
              onChange={(event) =>
                setDraft({ ...draft, setup_command: event.target.value })
              }
            />
          )}
        </Field>

        <div className="well px-3 py-2.5">
          <Toggle
            label="Stop after the first failure"
            checked={Boolean(draft.stop_on_failure)}
            onChange={(on) => setDraft({ ...draft, stop_on_failure: on })}
            hint="Faster, but the report then says nothing about the cases that never ran."
          />
        </div>

        <div>
          <div className="flex items-center justify-between pb-2">
            <p className="label">Cases</p>
            <Button
              onClick={() =>
                setDraft({
                  ...draft,
                  cases: [...cases, blankCase(cases.length)],
                })
              }
            >
              Add a case
            </Button>
          </div>

          {cases.length === 0 ? (
            <Empty>A suite with no cases runs nothing.</Empty>
          ) : (
            <ul className="space-y-3">
              {cases.map((one, index) => (
                <CaseEditor
                  key={index}
                  index={index}
                  spec={one}
                  catalogue={catalogue}
                  error={error}
                  onChange={(patch) => setCase(index, patch)}
                  onRemove={() =>
                    setDraft({
                      ...draft,
                      cases: cases.filter((_, at) => at !== index),
                    })
                  }
                />
              ))}
            </ul>
          )}
        </div>
      </div>
    </Dialog>
  );
}

function CaseEditor({
  index,
  spec,
  catalogue,
  error,
  onChange,
  onRemove,
}: {
  index: number;
  spec: TestCaseSpec;
  catalogue: TestCatalogue;
  error: unknown;
  onChange: (patch: Partial<TestCaseSpec>) => void;
  onRemove: () => void;
}) {
  const expectation = catalogue.expectations.find(
    (one) => one.name === spec.expectation,
  );

  return (
    <li
      className={clsx(
        "rounded-md border border-line p-3",
        !spec.is_active && "opacity-60",
      )}
    >
      <div className="flex items-start gap-2">
        <div className="grid flex-1 gap-3 sm:grid-cols-2">
          <Field label="Key" errors={fieldErrors(error, `cases.${index}.key`)}>
            {(props) => (
              <TextInput
                {...props}
                value={spec.key}
                placeholder="evicts-oldest"
                onChange={(event) =>
                  onChange({
                    key: event.target.value
                      .toLowerCase()
                      .replace(/[^a-z0-9-]+/g, "-"),
                  })
                }
              />
            )}
          </Field>
          <Field label="What it checks" hint="Shown in the report.">
            {(props) => (
              <TextInput
                {...props}
                value={spec.title}
                placeholder="Evicts the least recently used key"
                onChange={(event) => onChange({ title: event.target.value })}
              />
            )}
          </Field>
        </div>
        <Button
          tone="quiet"
          onClick={onRemove}
          aria-label={`Remove case ${index + 1}`}
        >
          Remove
        </Button>
      </div>

      <div className="mt-3">
        <Field
          label="Command"
          errors={fieldErrors(error, `cases.${index}.command`)}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={2}
              value={spec.command}
              placeholder="python -m pytest tests/test_eviction.py -q"
              onChange={(event) => onChange({ command: event.target.value })}
            />
          )}
        </Field>
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Must be true" hint={expectation?.detail}>
          {(props) => (
            <SelectInput
              {...props}
              value={spec.expectation}
              onChange={(event) =>
                onChange({ expectation: event.target.value })
              }
            >
              {catalogue.expectations.map((one) => (
                <option key={one.name} value={one.name}>
                  {one.label}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        {expectation?.needs_expected ? (
          <Field
            label="Expected"
            errors={fieldErrors(error, `cases.${index}.expected`)}
          >
            {(props) => (
              <TextInput
                {...props}
                value={spec.expected}
                onChange={(event) => onChange({ expected: event.target.value })}
              />
            )}
          </Field>
        ) : (
          <Field label="Expected exit code">
            {(props) => (
              <TextInput
                {...props}
                type="number"
                value={String(spec.expected_exit_code)}
                onChange={(event) =>
                  onChange({ expected_exit_code: Number(event.target.value) })
                }
              />
            )}
          </Field>
        )}
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Field label="Points">
          {(props) => (
            <TextInput
              {...props}
              type="number"
              min={0}
              step="0.5"
              value={String(spec.points)}
              onChange={(event) =>
                onChange({ points: Number(event.target.value) })
              }
            />
          )}
        </Field>
        <Field
          label="Timeout"
          hint={`Seconds. 0 follows the suite; at most ${catalogue.limits.case_timeout_s}.`}
        >
          {(props) => (
            <TextInput
              {...props}
              type="number"
              min={0}
              max={catalogue.limits.case_timeout_s}
              value={String(spec.timeout_s)}
              onChange={(event) =>
                onChange({ timeout_s: Number(event.target.value) })
              }
            />
          )}
        </Field>
      </div>

      <div className="mt-3 space-y-2">
        <Toggle
          label="Blocking"
          checked={spec.is_blocking}
          onChange={(on) => onChange({ is_blocking: on })}
          hint="A precondition rather than a point. Failing it is recorded as critical."
        />
        <Toggle
          label="Hidden"
          checked={spec.hidden}
          onChange={(on) => onChange({ hidden: on })}
          hint="Keeps this case's output out of the learner's report. The pass or fail still counts."
        />
        <Toggle
          label="Active"
          checked={spec.is_active}
          onChange={(on) => onChange({ is_active: on })}
          hint="An inactive case is kept but never run."
        />
      </div>
    </li>
  );
}
