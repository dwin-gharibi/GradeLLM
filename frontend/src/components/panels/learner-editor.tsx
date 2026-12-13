"use client";

import { useState } from "react";

import { Card } from "@/components/primitives";
import {
  Button,
  Field,
  FormErrors,
  SaveRow,
  TextInput,
  fieldErrors,
  useWrite,
} from "@/components/panels/form";
import { write, type LearnerRow } from "@/lib/panels";

export function LearnerEditor({
  learner,
  onChanged,
  onCancel,
}: {
  learner: LearnerRow | null;
  onChanged: (learner: LearnerRow | null) => void;
  onCancel?: () => void;
}) {
  const [name, setName] = useState(learner?.display_name ?? "");
  const [email, setEmail] = useState(learner?.email ?? "");
  const [ids, setIds] = useState<Array<[string, string]>>(
    Object.entries(learner?.external_ids ?? {}),
  );
  const [confirmDelete, setConfirmDelete] = useState(false);
  const { saving, error, savedAt, run } = useWrite();

  async function save() {
    const body = {
      display_name: name.trim(),
      email: email.trim(),
      external_ids: Object.fromEntries(
        ids
          .filter(([key]) => key.trim())
          .map(([key, value]) => [key.trim(), value.trim()]),
      ),
    };
    const result = learner
      ? await run(() => write.updateLearner(learner.id, body))
      : await run(() => write.createLearner(body));
    if (result) onChanged(result);
  }

  async function remove() {
    if (!learner) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    const done = await run(() => write.deleteLearner(learner.id));
    if (done !== null) onChanged(null);
  }

  return (
    <Card
      title={learner ? "Edit learner" : "New learner"}
      subtitle={
        learner
          ? "Their submissions and grades are unaffected by a rename."
          : "A learner can also be created implicitly by a submission."
      }
    >
      <div className="space-y-4">
        <FormErrors error={error} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Display name"
            errors={fieldErrors(error, "display_name")}
          >
            {(props) => (
              <TextInput
                {...props}
                value={name}
                onChange={(event) => setName(event.target.value)}
              />
            )}
          </Field>
          <Field label="Email" errors={fieldErrors(error, "email")}>
            {(props) => (
              <TextInput
                {...props}
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            )}
          </Field>
        </div>

        <div>
          <span className="label">External ids</span>
          <p className="mt-0.5 text-xs text-ink-muted">
            One per source system. This is what stops a Moodle sync and a chat
            bot creating the same person twice.
          </p>
          <ul className="mt-2 space-y-2">
            {ids.map(([key, value], index) => (
              <li key={index} className="flex gap-2">
                <TextInput
                  value={key}
                  aria-label={`Source ${index + 1}`}
                  placeholder="moodle"
                  onChange={(event) =>
                    setIds((rows) =>
                      rows.map((row, at) =>
                        at === index ? [event.target.value, row[1]] : row,
                      ),
                    )
                  }
                />
                <TextInput
                  value={value}
                  aria-label={`Identifier ${index + 1}`}
                  placeholder="4821"
                  onChange={(event) =>
                    setIds((rows) =>
                      rows.map((row, at) =>
                        at === index ? [row[0], event.target.value] : row,
                      ),
                    )
                  }
                />
                <Button
                  onClick={() =>
                    setIds((rows) => rows.filter((_, at) => at !== index))
                  }
                  aria-label={`Remove external id ${index + 1}`}
                >
                  Remove
                </Button>
              </li>
            ))}
          </ul>
          <Button
            className="mt-2"
            onClick={() => setIds((rows) => [...rows, ["", ""]])}
          >
            Add an id
          </Button>
        </div>

        <SaveRow
          saving={saving}
          savedAt={savedAt}
          onSave={save}
          onCancel={onCancel}
          onDelete={learner ? remove : undefined}
          saveLabel={learner ? "Save changes" : "Create learner"}
          deleteLabel={confirmDelete ? "Delete for good" : "Delete"}
          disabled={!name.trim()}
        />
        {confirmDelete && (
          <p className="text-xs text-bad">
            Deleting a learner deletes their submissions and every grade
            attached to them. Press delete again to confirm.
          </p>
        )}
      </div>
    </Card>
  );
}
