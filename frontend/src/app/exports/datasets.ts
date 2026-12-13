import {
  Award,
  BookOpen,
  FileText,
  Files,
  Trophy,
  Users,
  type LucideIcon,
} from "lucide-react";

export type DatasetKey =
  | "learners"
  | "assignments"
  | "submissions"
  | "grades"
  | "scoreboards"
  | "reports";

export interface Dataset {
  key: DatasetKey;
  title: string;
  icon: LucideIcon;
  read: string[];
  write?: string[];
  description: string;
  assignment?: boolean;
  href: string;
  link: string;
  sample?: Record<string, string | number>;
  instructions?: string;
  impact?: string;
}

export const datasets: Dataset[] = [
  {
    key: "learners",
    title: "Learners",
    icon: Users,
    read: ["submission.read"],
    write: ["submission.write"],
    description:
      "Learner names and email addresses. Keep this directory private.",
    href: "/learners",
    link: "Open learners",
    sample: { display_name: "Sample Learner", email: "learner@example.org" },
    instructions:
      "Provide a display name and a unique email for each new learner.",
    impact: "This adds learner records to the workspace.",
  },
  {
    key: "assignments",
    title: "Assignments",
    icon: BookOpen,
    read: ["rubric.read"],
    write: ["rubric.write"],
    description: "Assignment identifiers, instructions and deadlines.",
    href: "/assignments",
    link: "Open assignments",
    sample: { slug: "sample-averages", title: "Calculate an average" },
    instructions:
      "Provide slug and title. Optional fields are description, instructions, default_rubric (workspace rubric UUID), due_at (ISO date and time) and late_penalty_per_day (fraction from 0 to 1).",
    impact: "This adds assignments to the workspace.",
  },
  {
    key: "submissions",
    title: "Submissions",
    icon: Files,
    read: ["submission.read"],
    write: ["submission.write"],
    description:
      "Submission records with file counts and up to 16 files of available inline text per submission. Binary file contents are excluded.",
    assignment: true,
    href: "/submissions",
    link: "Open submissions",
    sample: {
      assignment: "sample-averages",
      learner_email: "learner@example.org",
      external_ref: "average-attempt-1",
      text: "The mean is the sum divided by the number of values.",
    },
    instructions:
      "Use an existing assignment slug and learner email, a unique external_ref and text. For multiple files replace text with files, an array of objects with path and text. Encode this array as JSON in CSV. Use up to 16 unique relative paths per submission, 120 KiB per file, with no archives.",
    impact:
      "This adds submissions without starting grading or sending notifications.",
  },
  {
    key: "grades",
    title: "Grades",
    icon: Award,
    read: ["run.read", "submission.read"],
    write: ["run.override"],
    description:
      "Individual criterion scores. Choose Reports for total scores by run.",
    assignment: true,
    href: "/runs",
    link: "Open runs",
    sample: {
      run_id: "00000000-0000-0000-0000-000000000000",
      criterion: "correctness",
      points: 8,
      original_points: 6,
      reason: "The solution handles the empty input in the first branch.",
    },
    instructions:
      "Start with a Grades export or the template. Keep only the criteria you want to change on completed or review-pending, unreleased runs. Edit points, leave original_points unchanged and give a reason of at least 8 characters. Keep the run_id and criterion for each score.",
    impact:
      "This corrects existing grades. It does not release results or feed the changes into judge calibration.",
  },
  {
    key: "scoreboards",
    title: "Scoreboards",
    icon: Trophy,
    read: ["run.read"],
    write: ["rubric.write"],
    description: "Board settings, assignment selection and ranking rules.",
    href: "/scoreboards",
    link: "Manage scoreboard sharing",
    sample: {
      slug: "practice-board",
      title: "Practice results",
      assignments: "sample-averages",
      ranking: "percentage",
      naming: "anonymous",
    },
    instructions:
      "Provide slug, title and up to 64 assignments. Separate assignment slugs with semicolons or use a JSON array. Optional fields include description, ranking (points, percentage, best_of or latest) and naming (display_name, handle or anonymous).",
    impact:
      "Imported boards start private. Review names and visibility in Scoreboards before sharing a link.",
  },
  {
    key: "reports",
    title: "Reports",
    icon: FileText,
    read: ["run.read", "submission.read"],
    description:
      "Run totals for review. Export only. Choose Grades to import criterion corrections.",
    assignment: true,
    href: "/runs",
    link: "Open run reports",
  },
];

export function allowed(dataset: Dataset, can: (scope: string) => boolean) {
  const read = dataset.read.every(can);
  return { read, write: read && !!dataset.write?.every(can) };
}

export function saveFile(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.download = filename;
  link.href = url;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
