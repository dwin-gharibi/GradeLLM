import type { Run } from "@/lib/api";

export type LabeledRun = Run & {
  learner_name?: string | null;
  assignment_title?: string;
};
