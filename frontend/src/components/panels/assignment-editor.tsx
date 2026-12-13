"use client";

import { useState } from "react";

import { Card } from "@/components/primitives";
import {
  Field,
  FormErrors,
  SaveRow,
  SelectInput,
  TextArea,
  TextInput,
  fieldErrors,
  useWrite,
} from "@/components/panels/form";
import { write, type AssignmentRow, type RubricRow } from "@/lib/panels";

function localDeadline(timestamp?: string | null) {
  if (!timestamp) return "";
  const date = new Date(timestamp);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16);
}

export function AssignmentEditor({
  assignment,
  rubrics,
  onChanged,
  onCancel,
}: {
  assignment: AssignmentRow | null;
  rubrics: RubricRow[];
  onChanged: () => void;
  onCancel?: () => void;
}) {
  const [slug, setSlug] = useState(assignment?.slug ?? "");
  const [title, setTitle] = useState(assignment?.title ?? "");
  const [description, setDescription] = useState(assignment?.description ?? "");
  const [instructions, setInstructions] = useState(
    assignment?.instructions ?? "",
  );
  const [rubric, setRubric] = useState(assignment?.default_rubric ?? "");
  const [penalty, setPenalty] = useState(
    String(assignment?.late_penalty_per_day ?? 0),
  );
  const originalDue = localDeadline(assignment?.due_at);
  const [dueAt, setDueAt] = useState(originalDue);
  const invalidPenalty =
    !penalty.trim() ||
    !Number.isFinite(Number(penalty)) ||
    Number(penalty) < 0 ||
    Number(penalty) > 1;
  const [confirmDelete, setConfirmDelete] = useState(false);
  const { saving, error, savedAt, run } = useWrite();

  async function save() {
    const body = {
      slug: slug.trim(),
      title: title.trim(),
      description,
      instructions,
      default_rubric: rubric || null,
      late_penalty_per_day: Number(penalty),
      due_at:
        dueAt === originalDue
          ? (assignment?.due_at ?? null)
          : dueAt
            ? new Date(dueAt).toISOString()
            : null,
    };
    const result = assignment
      ? await run(() => write.updateAssignment(assignment.id, body))
      : await run(() => write.createAssignment(body));
    if (result) onChanged();
  }

  async function remove() {
    if (!assignment) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    const done = await run(() => write.deleteAssignment(assignment.id));
    if (done !== null) onChanged();
  }

  return (
    <Card
      title={assignment ? `Edit ${assignment.slug}` : "New assignment"}
      subtitle={
        assignment
          ? "Changes apply to future grading runs."
          : "Add a title and stable identifier, then set the grading defaults."
      }
    >
      <fieldset
        disabled={saving}
        aria-label="Assignment details"
        className="min-w-0 space-y-4"
      >
        <FormErrors error={error} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Slug"
            hint="Integrations use this identifier. It stays fixed after creation."
            errors={fieldErrors(error, "slug")}
          >
            {(props) => (
              <TextInput
                {...props}
                maxLength={128}
                value={slug}
                disabled={Boolean(assignment)}
                onChange={(event) => setSlug(event.target.value)}
                placeholder="lru-cache"
              />
            )}
          </Field>

          <Field label="Title" errors={fieldErrors(error, "title")}>
            {(props) => (
              <TextInput
                {...props}
                maxLength={255}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                placeholder="Implement an LRU cache"
              />
            )}
          </Field>
        </div>

        <Field label="Description" errors={fieldErrors(error, "description")}>
          {(props) => (
            <TextArea
              {...props}
              rows={2}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          )}
        </Field>

        <Field
          label="Instructions"
          hint="Judges receive these instructions with the submission."
          errors={fieldErrors(error, "instructions")}
        >
          {(props) => (
            <TextArea
              {...props}
              rows={5}
              value={instructions}
              onChange={(event) => setInstructions(event.target.value)}
              className="font-mono text-xs"
            />
          )}
        </Field>

        <div className="grid min-w-0 gap-4 lg:grid-cols-2 xl:grid-cols-3">
          <Field
            label="Default rubric"
            errors={fieldErrors(error, "default_rubric")}
            hint="Used when a submission arrives without one."
          >
            {(props) => (
              <SelectInput
                {...props}
                value={rubric}
                onChange={(event) => setRubric(event.target.value)}
              >
                <option value="">None</option>
                {rubric && !rubrics.some((item) => item.id === rubric) && (
                  <option value={rubric}>Current rubric</option>
                )}
                {rubrics.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.title} · {option.slug}@{option.version}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>

          <Field
            label="Due"
            hint={
              "Local time · " + Intl.DateTimeFormat().resolvedOptions().timeZone
            }
            errors={fieldErrors(error, "due_at")}
          >
            {(props) => (
              <TextInput
                {...props}
                type="datetime-local"
                value={dueAt}
                onChange={(event) => setDueAt(event.target.value)}
              />
            )}
          </Field>

          <Field
            label="Late penalty per day"
            hint={
              invalidPenalty
                ? undefined
                : (Number(penalty) * 100).toLocaleString() +
                  "% per day · 0.05 means 5%"
            }
            errors={
              invalidPenalty
                ? ["Enter a fraction between 0 and 1."]
                : fieldErrors(error, "late_penalty_per_day")
            }
          >
            {(props) => (
              <TextInput
                {...props}
                type="number"
                step="0.01"
                min="0"
                max="1"
                value={penalty}
                onChange={(event) => setPenalty(event.target.value)}
              />
            )}
          </Field>
        </div>

        <SaveRow
          saving={saving}
          savedAt={savedAt}
          onSave={save}
          onCancel={onCancel}
          onDelete={assignment ? remove : undefined}
          saveLabel={assignment ? "Save changes" : "Create assignment"}
          deleteLabel={confirmDelete ? "Delete for good" : "Delete"}
          disabled={!slug.trim() || !title.trim() || invalidPenalty}
        />
        {confirmDelete && (
          <p className="text-xs text-bad">
            Deleting an assignment removes its submissions and their runs. Press
            delete again to confirm, or{" "}
            <button
              type="button"
              onClick={() => setConfirmDelete(false)}
              className="underline"
            >
              cancel
            </button>
            .
          </p>
        )}
      </fieldset>
    </Card>
  );
}
