import type { Capabilities } from "@/lib/api";
import type { FieldSchema } from "@/lib/configuration";

export const sections: Record<
  string,
  { title: string; icon: string; summary: string }
> = {
  grading: {
    title: "Grading",
    icon: "runs",
    summary: "Set a budget and timing limits for each run.",
  },
  policy: {
    title: "Grade policies",
    icon: "review",
    summary:
      "Control grade release, late work, resubmissions and academic integrity.",
  },
  agents: {
    title: "Grader agents",
    icon: "graders",
    summary: "Choose a lead profile and the specialists it can consult.",
  },
  judges: {
    title: "Judge panels",
    icon: "judges",
    summary: "Choose the panel and how it considers prior scores and media.",
  },
  quotas: {
    title: "Quotas",
    icon: "queue",
    summary: "Limit request volume, spending and concurrent grading.",
  },
  sandbox: {
    title: "Sandbox",
    icon: "tests",
    summary: "Set isolation and resource limits for running submissions.",
  },
  integrations: {
    title: "Integrations",
    icon: "integrations",
    summary: "Choose which connectors receive grading events.",
  },
  notifications: {
    title: "Notifications",
    icon: "bell",
    summary:
      "Choose when the workspace sends alerts and who receives escalations.",
  },
  retention: {
    title: "Data retention",
    icon: "history",
    summary:
      "Set how long records are kept. Leave a period blank to remove its time limit.",
  },
  privacy: {
    title: "Privacy",
    icon: "access",
    summary: "Control which learner details and evidence appear in feedback.",
  },
  console: {
    title: "Workspace appearance",
    icon: "sliders",
    summary:
      "Set the title, color and dashboard defaults for everyone in this workspace.",
  },
};

export const workspaceOnly = new Set([
  "quotas",
  "retention",
  "console",
  "notifications",
  "integrations",
]);

const labels: Record<string, string> = {
  "grading.run_budget_usd": "Budget per run",
  "grading.step_timeout_s": "Time limit per step",
  "grading.enable_step_cache": "Reuse step results",
  "grading.judge_mode": "Judging style",
  "grading.excluded_workers": "Workers to skip",
  "grading.seed": "seed",
  "judges.panel": "Panel members",
  "judges.agentic_panel": "Judges for agent grading",
  "judges.max_panel_size": "Maximum panel size",
  "judges.parallelism": "Simultaneous model calls",
  "judges.media_mode": "Media handling",
  "agents.enabled": "Use grader agents",
  "agents.native_media": "Send images and voice to the agent",
  "agents.subagents": "Specialists",
  "agents.max_steps": "Maximum steps",
  "agents.max_reflections": "Maximum self-reviews",
  "quotas.daily_budget_usd": "Daily budget",
  "quotas.max_concurrent_runs": "Concurrent run limit",
  "sandbox.provider": "Execution provider",
  "sandbox.allow_unisolated": "allow unisolated execution",
  "sandbox.timeout_s": "Execution time limit",
  "sandbox.memory_mb": "Memory limit",
  "sandbox.cpus": "CPU allocation",
  "sandbox.network": "Network access",
  "sandbox.max_commands": "Command limit",
  "integrations.notify_events": "Events to send",
  "notifications.quiet_hours_start": "Start of quiet hours",
  "notifications.quiet_hours_end": "End of quiet hours",
  "notifications.defer_in_quiet_hours": "Delay alerts during quiet hours",
  "notifications.min_severity": "Minimum alert severity",
  "retention.evidence_days": "Keep grading evidence",
  "retention.submission_days": "Keep submissions",
  "retention.run_days": "Keep grading runs",
  "retention.audit_days": "Keep audit records",
  "retention.purge_enabled": "Delete expired data",
  "privacy.redact_pii_in_feedback": "Hide personal information in feedback",
  "privacy.extra_pii_patterns": "Additional patterns to redact",
  "privacy.share_evidence_with_learner": "Share evidence with learners",
  "policy.auto_release": "Release grades automatically",
  "policy.respect_review_flag": "Require flagged grades to be reviewed",
  "policy.min_release_confidence": "Minimum confidence for release",
  "policy.max_release_disagreement": "Maximum disagreement for release",
  "policy.release_delay_minutes": "Release delay",
  "policy.escalate_below_confidence": "Escalate below this confidence",
  "policy.late.grace_hours": "Grace period",
  "policy.late.max_penalty_ratio": "Maximum late penalty",
  "policy.late.zero_after_days": "Give a zero after",
  "policy.resubmission.max_attempts": "Maximum attempts",
  "policy.resubmission.cooldown_minutes": "Wait between attempts",
  "policy.resubmission.allow_after_release":
    "Accept new attempts after release",
  "policy.integrity.flag_similarity": "Similarity threshold for review",
  "policy.integrity.hold_similarity": "Similarity threshold for a hold",
  "policy.integrity.action": "Response to high similarity",
  "policy.integrity.manipulation_action": "Response to manipulation",
  "policy.authorship.enabled": "Check authorship",
  "policy.authorship.flag_score": "Score threshold for review",
  "policy.authorship.hold_score": "Score threshold for a hold",
  "policy.authorship.action": "Response to authorship concerns",
  "console.accent": "Accent color",
  "console.density": "Layout density",
  "console.dashboard_refresh_seconds": "Refresh dashboard every",
};

export const units: Record<string, string> = {
  "grading.run_budget_usd": "USD",
  "grading.step_timeout_s": "seconds",
  "quotas.daily_budget_usd": "USD",
  "sandbox.timeout_s": "seconds",
  "sandbox.memory_mb": "MB",
  "sandbox.cpus": "cores",
  "retention.evidence_days": "days",
  "retention.submission_days": "days",
  "retention.run_days": "days",
  "retention.audit_days": "days",
  "policy.release_delay_minutes": "minutes",
  "policy.late.grace_hours": "hours",
  "policy.late.zero_after_days": "days",
  "policy.resubmission.cooldown_minutes": "minutes",
  "console.dashboard_refresh_seconds": "seconds",
};

export function fieldLabel(path: string) {
  return labels[path] ?? path.split(".").at(-1)!.replaceAll("_", " ");
}

export function groupLabel(path: string) {
  const groups: Record<string, string> = {
    "policy.late": "Late work",
    "policy.resubmission": "Resubmissions",
    "policy.integrity": "Academic integrity",
    "policy.authorship": "Authorship checks",
  };
  return groups[path] ?? sections[path]?.title ?? path.replaceAll("_", " ");
}

export const help: Record<string, string> = {
  "grading.run_budget_usd":
    "Leave blank to allow unlimited spending on a single run.",
  "grading.step_timeout_s": "Stop a grading step if it takes longer than this.",
  "grading.enable_step_cache":
    "Skip work already completed for the same inputs.",
  "grading.excluded_workers":
    "Selected workers won’t collect evidence for these runs.",
  "grading.seed": "Keep the same random seed to help reproduce a run.",
  "grading.judge_mode": "Choose the approach judges use when evaluating work.",
  "judges.panel":
    "Judges run in selection order up to the maximum panel size. Remove and reselect a judge to move it to the end.",
  "judges.agentic_panel":
    "Choose which judges can participate in agent grading.",
  "judges.media_mode":
    "Use the deployment default, send native media or sample the input.",
  "agents.native_media":
    "With grader agents enabled, send original images and audio for each matching criterion to the configured model. This is separate from panel sampling. Limit 8 files and 8 MiB per criterion.",
  "agents.lead_profile": "The lead uses the tools granted to this profile.",
  "agents.subagents":
    "Leave empty to allow all other active specialists. Select up to 12.",
  "agents.enabled":
    "Use an agent model for standard rubric criteria. Pipeline branches keep their own judges.",
  "quotas.daily_budget_usd":
    "Leave blank for no daily spending limit across all runs.",
  "sandbox.provider":
    "Enter a registered provider name. Use none to disable code execution.",
  "sandbox.allow_unisolated":
    "Allows code to run with the worker’s privileges. Keep off for untrusted submissions.",
  "sandbox.network":
    "Allow the submission to access the network during execution.",
  "sandbox.timeout_s": "Stop submissions that exceed this duration.",
  "integrations.allowed_connectors":
    "Leave empty to allow all active connectors subscribed to each event.",
  "integrations.notify_events":
    "Only selected events are delivered to subscribed connectors.",
  "notifications.escalation_recipients": "Enter one email address per line.",
  "notifications.quiet_hours_start":
    "Use a 24-hour clock. Set both hours or leave both blank.",
  "notifications.quiet_hours_end": "The hour when quiet hours end.",
  "retention.purge_enabled":
    "Allow deletion of expired records. Keep the audit log for at least 30 days when enabled.",
  "privacy.extra_pii_patterns":
    "Enter one regular expression per line. Commas inside a pattern are preserved.",
  "policy.respect_review_flag":
    "Hold grades marked for review even if automatic release is on.",
  "policy.min_release_confidence":
    "A score of 0.85 requires at least 85% confidence before automatic release.",
  "policy.late.penalty_per_day":
    "Use a fraction of the grade. For example, 0.1 deducts 10% per day.",
  "policy.late.max_penalty_ratio":
    "Cap the total deduction. A value of 0.5 caps it at 50%.",
  "policy.late.zero_after_days":
    "Leave blank to avoid an automatic zero for late work.",
  "policy.resubmission.max_attempts":
    "Leave blank to allow unlimited attempts.",
  "policy.integrity.hold_similarity":
    "Use a threshold at or above the flag threshold.",
  "console.accent":
    "Personal appearance choices take precedence over workspace defaults.",
};

const options: Record<string, string[]> = {
  "policy.integrity.action": ["flag", "hold", "zero"],
  "policy.integrity.manipulation_action": ["none", "flag", "hold", "zero"],
  "policy.authorship.action": ["none", "flag", "hold"],
};

export function fieldSchema(
  path: string,
  schema: FieldSchema,
  capabilities?: Capabilities,
  leads?: string[],
  lead?: unknown,
): FieldSchema {
  const judges = capabilities?.judges.map((judge) => judge.name);
  const choices: Record<string, string[] | undefined> = {
    "grading.excluded_workers": capabilities?.workers.map(
      (worker) => worker.name,
    ),
    "judges.panel": judges,
    "judges.agentic_panel": judges,
    "agents.subagents":
      leads &&
      Array.from(
        new Set(["correctness", "documentation", "security", ...leads]),
      ).filter((name) => name !== lead),
    "integrations.allowed_connectors": capabilities?.connectors
      .filter((item) => item.is_sink)
      .map((item) => item.name),
    "integrations.notify_events": [
      "run.completed",
      "run.needs_review",
      "grade.released",
      "submission.received",
    ],
  };
  return {
    ...schema,
    description: schema?.description ?? help[path],
    enum:
      path === "agents.lead_profile" && leads
        ? ["", ...leads]
        : (schema?.enum ?? options[path]),
    choices: choices[path]?.length ? choices[path] : schema?.choices,
  };
}
