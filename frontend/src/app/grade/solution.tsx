"use client";

import { useRef, useState } from "react";
import {
  ArrowLeft,
  ListChecks,
  CloudUpload,
  FileText,
  Paperclip,
  UserRound,
  X,
} from "lucide-react";
import { Button, Field, TextInput } from "@/components/panels/form";
import SourceEditor from "@/components/source-editor";
import { actions, GradeSection, sheet } from "./section";
import { formatBytes } from "@/lib/panels";

export interface Solution {
  name: string;
  email: string;
  path: string;
  text: string;
  uploads: File[];
}

export const blankSolution: Solution = {
  name: "",
  email: "",
  path: "solution.txt",
  text: "",
  uploads: [],
};

export function solutionError(solution: Solution) {
  if (!solution.text.trim() && !solution.uploads.length)
    return "Paste a solution or attach at least one file.";
  const paths = solution.uploads.map((file) => file.name);
  if (solution.text.trim()) paths.push(solution.path.trim());
  if (
    paths.some(
      (path) =>
        !path ||
        path.startsWith("/") ||
        path.includes("\\") ||
        path.split("/").some((part) => !part || part === "." || part === ".."),
    )
  ) {
    return "Use a file name or relative path, such as src/main.py.";
  }
  if (new Set(paths).size !== paths.length)
    return "Each attached or pasted file needs a unique name.";
  if (solution.uploads.some((file) => !file.size))
    return "Remove empty files before continuing.";
  return "";
}

export function SolutionStep({
  value,
  onChange,
  back,
  next,
}: {
  value: Solution;
  onChange: (next: Solution) => void;
  back: () => void;
  next: () => void;
}) {
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const update = (change: Partial<Solution>) =>
    onChange({ ...value, ...change });
  const problem = solutionError(value);
  const started = value.text.length || value.uploads.length;
  return (
    <form
      className={sheet}
      onSubmit={(event) => {
        event.preventDefault();
        if (!problem) next();
      }}
    >
      <GradeSection
        icon={UserRound}
        title="Learner"
        subtitle="Leave both fields blank to submit anonymously."
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Learner name">
            {(props) => (
              <TextInput
                {...props}
                value={value.name}
                maxLength={255}
                onChange={(event) => update({ name: event.target.value })}
              />
            )}
          </Field>
          <Field
            label="Learner email"
            hint="Use the same email address for each attempt by this learner."
          >
            {(props) => (
              <TextInput
                {...props}
                value={value.email}
                type="email"
                autoComplete="off"
                onChange={(event) => update({ email: event.target.value })}
              />
            )}
          </Field>
        </div>
      </GradeSection>
      <GradeSection
        icon={FileText}
        title="Solution"
        subtitle="Paste an answer, attach files, or do both."
      >
        <div className="space-y-4">
          <div className="space-y-2">
            <p className="text-[13px] font-medium">Solution text</p>
            <SourceEditor
              label="Solution text"
              filename={value.path}
              value={value.text}
              onChange={(text) => update({ text })}
            />
          </div>
          {value.text.trim() && (
            <Field
              label="Solution file name"
              hint="Match the name your tests expect, such as solution.py for a Python module."
            >
              {(props) => (
                <TextInput
                  {...props}
                  value={value.path}
                  onChange={(event) => update({ path: event.target.value })}
                />
              )}
            </Field>
          )}
          <div
            className={
              "flex flex-wrap items-center gap-3 rounded-lg border border-dashed px-4 py-4 transition-colors " +
              (dragging
                ? "border-accent bg-accent-soft"
                : "border-line-strong bg-surface-sunken")
            }
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              if (event.dataTransfer.files.length)
                update({
                  uploads: [
                    ...value.uploads,
                    ...Array.from(event.dataTransfer.files),
                  ],
                });
            }}
          >
            <input
              ref={fileInput}
              type="file"
              multiple
              className="hidden"
              aria-label="Upload solution files"
              onChange={(event) => {
                update({
                  uploads: [
                    ...value.uploads,
                    ...Array.from(event.target.files ?? []),
                  ],
                });
                event.target.value = "";
              }}
            />
            <Button onClick={() => fileInput.current?.click()}>
              <Paperclip size={16} aria-hidden />
              Attach files
            </Button>
            <span className="inline-flex items-center gap-2 text-[13px] text-ink-muted">
              <CloudUpload size={17} aria-hidden />{" "}
              {dragging ? "Drop to attach" : "Or drop files here"}
            </span>
          </div>
          {value.uploads.length > 0 && (
            <ul className="divide-y divide-line" aria-label="Attached files">
              {value.uploads.map((file, index) => (
                <li
                  key={index}
                  className="flex items-center gap-3 py-2 text-sm"
                >
                  <FileText
                    size={16}
                    className="shrink-0 text-accent"
                    aria-hidden
                  />
                  <span className="min-w-0 flex-1">{file.name}</span>
                  <span className="text-xs text-ink-muted">
                    {formatBytes(file.size)}
                  </span>
                  <button
                    type="button"
                    aria-label={`Remove ${file.name}`}
                    className="rounded-lg p-2 text-ink-muted hover:bg-bad-soft hover:text-bad"
                    onClick={() =>
                      update({
                        uploads: value.uploads.filter((_, i) => index !== i),
                      })
                    }
                  >
                    <X size={16} aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {Boolean(started) && problem && (
            <p role="alert" className="text-sm text-bad">
              {problem}
            </p>
          )}
        </div>
      </GradeSection>
      <div className={actions}>
        <Button onClick={back}>
          <ArrowLeft size={16} aria-hidden /> Back
        </Button>
        <Button type="submit" tone="primary" disabled={Boolean(problem)}>
          <ListChecks size={16} aria-hidden /> Choose judges and tests
        </Button>
      </div>
    </form>
  );
}
