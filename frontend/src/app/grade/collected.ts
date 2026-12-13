import type { RunStatus } from "@/lib/api";
import type { SubmissionRow } from "@/lib/panels";

export type Collected = SubmissionRow & { latest_status?: RunStatus | null };

export function canGradeCollected(can: (permission: string) => boolean) {
  return ["submission.read", "run.read", "run.execute", "rubric.read"].every(
    can,
  );
}

const sourceNames: Record<string, string> = {
  upload: "Upload",
  api: "API",
  canvas: "Canvas",
  figma: "Figma",
  github: "GitHub",
  gitlab: "GitLab",
  google_classroom: "Google Classroom",
  google_drive: "Google Drive",
  juniora: "Juniora",
  moodle: "Moodle",
  quera: "Quera",
  s3: "Amazon S3",
  telegram: "Telegram",
  url: "URL",
};

export function sourceTitle(source: string) {
  return Object.hasOwn(sourceNames, source)
    ? sourceNames[source]
    : source.replaceAll("_", " ") || "Other";
}
