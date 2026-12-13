"use client";

import Link from "next/link";
import { useState } from "react";
import { BellRing, Cable, FileCode2, Inbox, Send } from "lucide-react";
import { Icon } from "@/components/icon";
import { Button, SelectInput } from "@/components/panels/form";
import { ErrorNote } from "@/components/primitives";
import { useToast } from "@/components/ui/toast";
import { useSettingsList } from "@/lib/use-settings-list";
import type { Assignment } from "@/lib/api";

const paths = [
  {
    task: "import",
    icon: Inbox,
    title: "Import submissions",
    text: "Courses, repositories and files",
  },
  {
    task: "results",
    icon: Send,
    title: "Send results",
    text: "Gradebooks, webhooks and apps",
  },
  {
    task: "push",
    icon: BellRing,
    title: "Push notifications",
    text: "Devices, email and team chat",
  },
];

export function ConnectionPaths() {
  return (
    <nav
      aria-label="Set up integrations"
      className="panel grid divide-y divide-line md:grid-cols-3 md:divide-x md:divide-y-0"
    >
      {paths.map(({ task, icon: Symbol, title, text }) => (
        <Link
          href={"/integrations?view=catalog&task=" + task}
          key={task}
          scroll={false}
          className="group flex min-w-0 items-center gap-3 px-4 py-4 transition-colors hover:bg-surface-muted focus-visible:z-10 lg:px-5"
        >
          <Symbol
            size={20}
            strokeWidth={1.65}
            aria-hidden
            className="shrink-0 text-ink-muted transition-colors group-hover:text-accent"
          />
          <span className="min-w-0">
            <span className="block text-sm font-semibold group-hover:text-accent">
              {title}
            </span>
            <span className="mt-0.5 block text-xs leading-5 text-ink-muted">
              {text}
            </span>
          </span>
        </Link>
      ))}
    </nav>
  );
}

export function SubmissionExample() {
  const [open, setOpen] = useState(false);
  const [slug, setSlug] = useState("");
  const assignments = useSettingsList<Assignment>(
    open ? "/assignments/" : null,
  );
  const toast = useToast();
  const payload = JSON.stringify(
    {
      assignment: slug || "your-assignment-slug",
      source: "course-portal",
      learner_name: "Example learner",
      external_learner_id: "course-123",
      files: [
        { path: "solution.py", content: "def add(a, b):\n    return a + b" },
      ],
      auto_evaluate: false,
    },
    null,
    2,
  );
  return (
    <details
      className="panel px-4 text-[13px]"
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary className="flex cursor-pointer items-center gap-2 py-3 font-medium">
        <Cable size={16} aria-hidden /> Submit answers from your own app
      </summary>
      {open && (
        <div className="space-y-3 border-t border-line py-4">
          <p className="max-w-3xl leading-5 text-ink-muted">
            Send JSON to{" "}
            <code className="text-ink">POST /api/v1/submissions/</code> from
            your server. Use a service key with <code>submission.write</code> in
            the Bearer authorization header and the workspace slug in{" "}
            <code>X-Tenant</code>. Keep keys out of browser code.
          </p>
          {assignments.error && <ErrorNote error={assignments.error} />}
          <div className="flex flex-wrap items-center gap-2">
            <div className="min-w-0 max-w-full sm:w-80">
              <SelectInput
                aria-label="Example assignment"
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
              >
                <option value="">
                  {assignments.isLoading
                    ? "Loading assignments…"
                    : "Choose an assignment"}
                </option>
                {assignments.data?.results.map((a) => (
                  <option key={a.id} value={a.slug}>
                    {a.title}
                  </option>
                ))}
              </SelectInput>
            </div>
            <Button
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(payload);
                  toast.success("Copied example JSON.");
                } catch (err) {
                  toast.error("Could not copy the example", err);
                }
              }}
            >
              <Icon name="copy" size={15} />
              Copy JSON
            </Button>
          </div>
          <pre
            dir="ltr"
            className="max-w-full overflow-auto rounded-md bg-surface-sunken p-4 text-xs leading-5"
          >
            {payload}
          </pre>
          <p className="max-w-3xl leading-5 text-ink-muted">
            For a PDF or image, use <code>content_base64</code> in place of{" "}
            <code>content</code>. This example saves the answer for review. Set{" "}
            <code>auto_evaluate</code> to true with <code>run.execute</code> and
            a default rubric to request a grade.
          </p>
          <Link
            href="/submissions?source=course-portal"
            className="inline-flex items-center gap-2 font-medium text-accent hover:underline"
          >
            <FileCode2 size={15} aria-hidden />
            View course-portal submissions
          </Link>
        </div>
      )}
    </details>
  );
}
