import type { Scene } from "./grading-scene";

type Subject = {
  title: string;
  text: string;
  next: [Scene, Scene];
  action: [string, string];
};

export type TitleScene =
  | "sandbox"
  | "docker"
  | "opensandbox"
  | "storage"
  | "workers"
  | "suites"
  | "panel"
  | "catalog"
  | "portfolio"
  | "audit"
  | "history"
  | "run"
  | "assignments"
  | "schedule"
  | "search"
  | "rules"
  | "workspace"
  | "transfer"
  | "dispatch"
  | "gateway"
  | "pack"
  | "brief"
  | "medal";

export const subjects: Record<TitleScene, Subject> = {
  sandbox: {
    title: "Sandboxes",
    text: "Choose a provider configured by the operator. Set CPU, memory, time and command limits, then assign the profile to a reviewer. Each reviewer assigned to a named sandbox gets a private session.",
    next: ["docker", "opensandbox"],
    action: ["/settings/sandboxes", "Manage sandboxes"],
  },
  docker: {
    title: "Docker",
    text: "A Docker target runs the reviewer in a disposable container. The worker needs access to the configured runtime and image. Check the deployment before assigning a Docker profile.",
    next: ["sandbox", "workers"],
    action: ["/docs/sandboxes", "Read the sandbox guide"],
  },
  opensandbox: {
    title: "OpenSandbox",
    text: "An OpenSandbox target uses a separate sandbox service. Your operator sets up the connection. Select the configured target and limit how long the reviewer can work.",
    next: ["sandbox", "team"],
    action: ["/docs/sandboxes", "Check provider requirements"],
  },
  storage: {
    title: "Object storage",
    text: "GradeLLM keeps the original upload in shared storage and records its size and checksum in PostgreSQL. A runner verifies the files before handing a disposable copy to a sandbox.",
    next: ["files", "sandbox"],
    action: ["/docs/minio", "Read the storage guide"],
  },
  workers: {
    title: "Workers",
    text: "Check which file types each worker accepts and what it needs to run. Follow its dependencies to see which steps must finish first. The queue shows the progress of a specific run.",
    next: ["queue", "suites"],
    action: ["/capabilities", "Browse workers"],
  },
  suites: {
    title: "Test suites",
    text: "Group related checks in a suite. Map each case to the right criterion and check its points. Review the plan for blocking cases before enabling the suite for grading.",
    next: ["rubric", "trace"],
    action: ["/settings/tests", "Manage test suites"],
  },
  panel: {
    title: "Judge profiles",
    text: "Choose an available judge and save a scoring mode and instructions. Try the profile with a sample answer, then compare its reasoning with the expectations in your rubric.",
    next: ["judge", "compare"],
    action: ["/judges", "Manage judge profiles"],
  },
  catalog: {
    title: "Plugin library",
    text: "Find a tool by the file type or task you need. Check the capabilities available in this workspace before using it in a grading workflow.",
    next: ["build", "inspect"],
    action: ["/plugins", "Browse plugins"],
  },
  portfolio: {
    title: "Learner portfolio",
    text: "Follow one learner across assignments. Compare their attempts and open the supporting evidence to understand where their work improved.",
    next: ["history", "metrics"],
    action: ["/learners", "Find a learner"],
  },
  audit: {
    title: "Audit history",
    text: "Identify the action and its timestamp, then check the account that made the change. Use the affected record to follow up on a release, permission change or correction.",
    next: ["access", "trace"],
    action: ["/audit", "Open audit history"],
  },
  history: {
    title: "Grading runs",
    text: "Find an attempt by assignment, learner or status. Open a run to inspect its scores and evidence, or choose comparable attempts before checking what changed.",
    next: ["queue", "compare"],
    action: ["/runs", "Browse runs"],
  },
  run: {
    title: "Run detail",
    text: "Start with the score breakdown. Inspect the checks and judge reasoning behind a criterion, then follow the evidence timeline to see how the result was produced.",
    next: ["trace", "review"],
    action: ["/docs/results", "Read about results"],
  },
  assignments: {
    title: "Assignments",
    text: "Open an assignment to check the question, rubric and due date. Look at submitted work before interpreting the score distribution.",
    next: ["question", "files"],
    action: ["/assignments", "Browse assignments"],
  },
  schedule: {
    title: "Assignment setup",
    text: "Set the instructions, default rubric and deadline. Check the late penalty carefully before grading submissions received after the deadline.",
    next: ["question", "rubric"],
    action: ["/settings/assignments", "Manage assignments"],
  },
  search: {
    title: "Workspace search",
    text: "Start with the name or identifier of the record you need. Check the active workspace if an expected match is missing.",
    next: ["people", "assignments"],
    action: ["/search", "Open search"],
  },
  rules: {
    title: "Rule sets",
    text: "Choose the requirements to check before judges review a submission. Try a known example and confirm the rule reports the expected evidence.",
    next: ["flag", "review"],
    action: ["/settings/rules", "Manage rules"],
  },
  workspace: {
    title: "Workspace settings",
    text: "Choose a grading default, review member permissions or adjust your personal preferences. Check which workspace you are editing before making a change.",
    next: ["settings", "access"],
    action: ["/settings", "Open settings"],
  },
  transfer: {
    title: "Data transfers",
    text: "Use the template for your dataset. Preview the file, fix any row errors and check the changes before confirming. Keep downloaded learner records private.",
    next: ["files", "archive"],
    action: ["/exports", "Open imports and exports"],
  },
  dispatch: {
    title: "Event delivery",
    text: "Choose the events and assignments a destination should receive. Test with a sample record and confirm the receiver accepted the delivery before enabling it for learners.",
    next: ["connect", "results"],
    action: ["/docs/webhooks", "Read the delivery guide"],
  },
  gateway: {
    title: "Model gateway",
    text: "Check which models are available and how much each call costs. Review usage before setting a budget or giving an application a scoped key.",
    next: ["panel", "access"],
    action: ["/settings/gateway", "Open the gateway"],
  },
  pack: {
    title: "Multi-file submissions",
    text: "Keep files for one attempt together. Check relative paths and open the imported work to confirm the expected source files are present before grading.",
    next: ["input", "files"],
    action: ["/docs/multipart", "Read about file uploads"],
  },
  brief: {
    title: "Grading plan",
    text: "Check the rubric and the selected tests and judges. Confirm the evidence they can produce matches the criteria before starting the run.",
    next: ["suites", "panel"],
    action: ["/docs/first-grade", "Read the grading walkthrough"],
  },
  medal: {
    title: "Scoreboard",
    text: "Check which assignments and ranking method the board uses. A missing score may still be awaiting review or release.",
    next: ["results", "score"],
    action: ["/scoreboards", "Open scoreboards"],
  },
};

export function isTitleScene(scene: Scene): scene is TitleScene {
  return Object.hasOwn(subjects, scene);
}

const headers = new Map<string, Scene>([
  ["/settings/sandboxes", "sandbox"],
  ["/settings/tests", "suites"],
  ["/settings/assignments", "schedule"],
  ["/settings/rules", "rules"],
  ["/settings", "workspace"],
  ["/submissions", "files"],
  ["/assignments", "assignments"],
  ["/evidence", "trace"],
  ["/search", "search"],
  ["/judges", "panel"],
  ["/audit", "audit"],
  ["/runs", "history"],
  ["/scoreboards", "medal"],
  ["/plugins", "catalog"],
  ["/exports", "transfer"],
]);

const books = new Map<string, Scene>([
  ["/docs", "workspace"],
  ["/docs/tests", "suites"],
  ["/docs/judges", "panel"],
  ["/docs/learners", "portfolio"],
  ["/docs/sandboxes", "sandbox"],
  ["/docs/gateway", "gateway"],
  ["/docs/system-design", "workers"],
  ["/docs/deployment", "docker"],
  ["/docs/glossary", "catalog"],
  ["/docs/webhooks", "dispatch"],
  ["/docs/transfers", "transfer"],
  ["/docs/multipart", "pack"],
]);

export function pageScene(
  path: string,
  fallback: Scene,
  inline: boolean,
): Scene {
  if (inline) return books.get(path) ?? fallback;
  if (path === "/capabilities")
    return fallback === "connect" ? "dispatch" : "workers";
  if (path === "/grade" && fallback === "judge") return "brief";
  if (path.startsWith("/runs/")) return "run";
  if (path.startsWith("/learners/")) return "portfolio";
  if (path.startsWith("/me/") && fallback === "results") return "score";
  return headers.get(path) ?? fallback;
}
