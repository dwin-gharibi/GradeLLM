"use client";
import { useRef, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { ArrowUpRight } from "lucide-react";
import { Icon } from "@/components/icon";
import { PROVIDERS, ProviderMark } from "@/components/sandbox-provider";
import { Dialog } from "@/components/ui/dialog";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";
import {
  api,
  fetcher,
  type Me,
  type GraderProfile,
  type SandboxProfile,
  type SkillDescription,
} from "@/lib/api";
import {
  Button,
  Field,
  FormErrors,
  TextArea,
  TextInput,
  SelectInput,
  fieldErrors,
} from "@/components/panels/form";
const REVALIDATE = [
  (key: string) =>
    key.startsWith("/graders/") || key.startsWith("/sandbox-profiles/"),
];

type ToolAccess = "all" | "selected" | "none";
const READ_ONLY_BLOCKED = new Set([
  "run_command",
  "run_tests",
  "write_probe_test",
  "edit_file",
  "write_file",
  "test_browser",
  "desktop",
]);

function dormantTool(name: string) {
  return name.startsWith("remote_")
    ? "mcp_" + name.slice(7)
    : "inspect_" + name;
}

function SkillGroup({
  skills,
  held,
  onToggle,
  mcp = false,
  canManage = false,
}: {
  skills: SkillDescription[];
  held: Set<string>;
  onToggle: (skill: SkillDescription, on: boolean) => void;
  mcp?: boolean;
  canManage?: boolean;
}) {
  const [selectedOnly, setSelectedOnly] = useState(false);
  const [filter, setFilter] = useState("");
  const visible = skills.filter(
    (skill) =>
      (!selectedOnly || held.has(skill.name)) &&
      [skill.label, skill.name, skill.detail, ...skill.tools]
        .join(" ")
        .toLowerCase()
        .includes(filter.trim().toLowerCase()),
  );
  const title = mcp ? "MCP servers" : "Skills";
  const selected = skills.filter((skill) => held.has(skill.name)).length;
  const search = mcp ? "Find an MCP server" : "Find a skill";
  return (
    <section aria-label={title} className="space-y-2 border-t border-line pt-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <Icon
            name={mcp ? "connections" : "skills"}
            size={16}
            className="text-ink-muted"
          />
          {title}
          <span className="text-xs font-normal text-ink-muted">
            {selected} of {skills.length} selected
          </span>
        </h3>
        {mcp && canManage && (
          <Link
            href="/extensions"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
          >
            Connect MCP <ArrowUpRight size={14} aria-hidden />
            <span className="sr-only">in Extensions (opens a new tab)</span>
          </Link>
        )}
      </div>
      <p className="text-xs leading-relaxed text-ink-muted">
        {mcp
          ? skills.length
            ? "Grant individual tools from trusted servers. These can call remote services even in a read-only sandbox."
            : canManage
              ? "No active servers. In Extensions, choose Connect MCP and save a remote tool, then return here."
              : "No active servers. Ask a workspace administrator to connect an MCP tool in Extensions."
          : "Required skills are selected together. Removing a prerequisite also removes the skills that need it."}
      </p>
      {skills.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <TextInput
              aria-label={search}
              type="search"
              className="min-w-0 flex-1 basis-40"
              placeholder={
                mcp ? "Search servers and tools" : "Search skills and tools"
              }
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
            <button
              type="button"
              className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-accent hover:bg-accent-soft aria-pressed:bg-accent-soft"
              aria-pressed={selectedOnly}
              aria-label={mcp ? "Selected MCP servers only" : "Selected only"}
              onClick={() => setSelectedOnly(!selectedOnly)}
            >
              <Icon name="filter" size={14} /> Selected only
            </button>
          </div>
          <div className="max-h-80 divide-y divide-line overflow-y-auto rounded-md border border-line">
            {visible.length === 0 && (
              <p className="p-3 text-xs text-ink-muted">
                {mcp
                  ? "No servers match this search."
                  : "No skills match this search."}
              </p>
            )}
            {visible.map((skill) => (
              <label
                key={skill.name}
                className="flex cursor-pointer items-start gap-2.5 px-3 py-2.5 hover:bg-surface-muted has-[:checked]:bg-surface-sunken"
              >
                <input
                  type="checkbox"
                  aria-label={skill.label}
                  aria-describedby={"grant-" + skill.name}
                  className="mt-0.5 h-4 w-4 shrink-0 rounded accent-[rgb(var(--accent))]"
                  checked={held.has(skill.name)}
                  onChange={(e) => onToggle(skill, e.target.checked)}
                />
                <span className="min-w-0 flex-1">
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] font-medium">
                    {skill.label}
                    {skill.risk !== "none" && (
                      <span
                        className={
                          skill.risk === "high"
                            ? "delta bg-bad-soft text-bad"
                            : "delta bg-warn-soft text-warn"
                        }
                      >
                        {skill.risk} risk
                      </span>
                    )}
                  </span>
                  <span
                    id={"grant-" + skill.name}
                    className="mt-0.5 block text-xs leading-relaxed text-ink-muted"
                  >
                    {skill.detail}
                    {skill.requires.length > 0 && (
                      <span className="mt-1 block font-medium">
                        Requires {skill.requires.join(" + ")}
                      </span>
                    )}
                  </span>
                  <code className="mt-1 block text-[11px] text-ink-muted">
                    {skill.tools.join(" · ")}
                  </code>
                </span>
              </label>
            ))}
          </div>
        </>
      )}
    </section>
  );
}

export function GraderEditor({
  open,
  initial,
  skills,
  onClose,
  onSaved,
}: {
  open: boolean;
  initial: Partial<GraderProfile>;
  skills: SkillDescription[];
  onClose: () => void;
  onSaved?: () => void;
}) {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const canManage = (me?.permissions ?? me?.scopes ?? []).some(
    (permission) => permission === "*" || permission === "tenant.manage",
  );
  const action = useAction<GraderProfile>();
  const [error, setError] = useState<unknown>(null);
  const [draft, setDraft] = useState<Partial<GraderProfile>>(() => ({
    slug: initial.slug,
    title: initial.title,
    description: initial.description,
    brief: initial.brief,
    model: initial.model,
    skills:
      initial.skills?.length || initial.tool_allowlist?.length === 0
        ? (initial.skills ?? [])
        : ["read"],
    max_steps: initial.max_steps ?? 24,
    triggers: initial.triggers ?? [],
    sandbox_profile: initial.sandbox_profile ?? null,
    sandbox_mode: initial.sandbox_profile
      ? "isolated"
      : (initial.sandbox_mode ?? "shared"),
    harness: initial.harness ?? "standard",
    tool_allowlist: initial.tool_allowlist ?? null,
  }));
  const sandboxes = useSettingsList<SandboxProfile>(
    open ? "/sandbox-profiles/" : null,
  );
  const chosenSandbox = sandboxes.data?.results.find(
    (item) => item.id === draft.sandbox_profile,
  );
  const sandboxUnavailable = Boolean(
    draft.sandbox_profile &&
    (sandboxes.error || !chosenSandbox?.is_active || !chosenSandbox.configured),
  );
  const [narrowed, setNarrowed] = useState(false);
  const [access, setAccess] = useState<ToolAccess>(
    initial.tool_allowlist == null
      ? "all"
      : initial.tool_allowlist.length
        ? "selected"
        : "none",
  );
  const [toolFilter, setToolFilter] = useState("");
  const toolPreview = useRef<HTMLElement>(null);
  const editing = Boolean(initial.id);
  const held = new Set(draft.skills ?? []);
  const catalogue = new Map(skills.map((skill) => [skill.name, skill]));
  const unavailable = [...held].filter((name) => !catalogue.has(name));
  const wouldWiden = unavailable.some(
    (name) =>
      initial.tool_allowlist != null &&
      !initial.tool_allowlist.includes(dormantTool(name)),
  );
  const servers = skills.filter((skill) => skill.name.startsWith("remote_"));
  const local = skills.filter((skill) => !skill.name.startsWith("remote_"));
  const candidates = new Map<string, SkillDescription>();
  for (const name of held) {
    const skill = catalogue.get(name);
    if (skill) for (const tool of skill.tools) candidates.set(tool, skill);
  }
  const blocked = (tool: string) =>
    draft.sandbox_mode === "read_only" && READ_ONLY_BLOCKED.has(tool);
  const checked = (tool: string) =>
    draft.tool_allowlist == null || draft.tool_allowlist.includes(tool);
  const allowed = [...candidates.keys()].filter(checked);
  const effective = allowed.filter((tool) => !blocked(tool));
  const toolTitle = (name: string, skill: SkillDescription) =>
    skill.tool_specs?.find((spec) => spec.name === name)?.title ?? skill.label;
  const visibleTools = [...candidates].filter(([name, skill]) =>
    [name, toolTitle(name, skill), skill.label, skill.name]
      .join(" ")
      .toLowerCase()
      .includes(toolFilter.trim().toLowerCase()),
  );
  function chooseSandbox(id: string | null) {
    const preserve = Boolean(
      id && draft.sandbox_mode === "read_only" && allowed.some(blocked),
    );
    setNarrowed(preserve);
    if (preserve) setAccess(effective.length ? "selected" : "none");
    setDraft({
      ...draft,
      sandbox_profile: id,
      sandbox_mode: id ? "isolated" : draft.sandbox_mode,
      tool_allowlist: preserve ? effective : draft.tool_allowlist,
    });
  }

  function changeAccess(mode: ToolAccess) {
    setNarrowed(false);
    setToolFilter("");
    setAccess(mode);
    setDraft({
      ...draft,
      tool_allowlist: mode === "all" ? null : mode === "none" ? [] : effective,
    });
  }

  function toggleTool(tool: string, on: boolean) {
    setNarrowed(false);
    const next = new Set(draft.tool_allowlist ?? []);
    if (on) next.add(tool);
    else next.delete(tool);
    setDraft({ ...draft, tool_allowlist: [...next] });
  }

  function changeSkills(next: Set<string>) {
    const retained = new Set(
      [...next].flatMap(
        (name) => catalogue.get(name)?.tools ?? [dormantTool(name)],
      ),
    );
    if (!next.size) setAccess("none");
    setDraft({
      ...draft,
      skills: [...next],
      tool_allowlist: !next.size
        ? []
        : (draft.tool_allowlist?.filter((tool) => retained.has(tool)) ?? null),
    });
  }

  function toggleSkill(skill: SkillDescription, on: boolean) {
    const next = new Set(held);
    const pending = [skill.name];
    const visited = new Set<string>();
    while (pending.length) {
      const name = pending.pop()!;
      if (visited.has(name)) continue;
      visited.add(name);
      if (on) {
        next.add(name);
        pending.push(
          ...(skills.find((item) => item.name === name)?.requires ?? []),
        );
      } else {
        next.delete(name);
        if (name === "read") for (const id of unavailable) next.delete(id);
        pending.push(
          ...skills
            .filter((item) => item.requires.includes(name))
            .map((item) => item.name),
        );
      }
    }
    changeSkills(next);
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      variant="sheet"
      size="lg"
      dismissable={!action.busy}
      closeOnBackdrop={false}
      title={editing ? `Edit ${initial.title}` : "Define a reviewer"}
      description="Describe what to check, choose the tools and specify when this reviewer should run."
      footer={
        <div className="flex w-full flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            className="me-auto inline-flex min-h-9 items-center gap-1.5 text-xs font-medium tabular-nums text-accent hover:underline"
            disabled={action.busy}
            onClick={() => {
              toolPreview.current?.focus({ preventScroll: true });
              toolPreview.current?.scrollIntoView({ block: "center" });
            }}
          >
            <Icon name="eye" size={15} />
            <span>
              <span className="sr-only">Review </span>
              {effective.length} {effective.length === 1 ? "tool" : "tools"}
            </span>
          </button>
          <Button tone="quiet" onClick={onClose} disabled={action.busy}>
            Cancel
          </Button>
          <Button
            tone="primary"
            disabled={
              action.busy ||
              !draft.title?.trim() ||
              sandboxUnavailable ||
              !draft.slug?.trim() ||
              !draft.brief?.trim()
            }
            onClick={async () => {
              setError(null);
              const done = await action.run(
                () =>
                  editing
                    ? api.updateGrader(initial.id!, draft)
                    : api.createGrader(draft),
                {
                  success: editing ? "Saved." : "Reviewer defined.",
                  failure: editing
                    ? "Could not save it"
                    : "Could not define it",
                  revalidate: REVALIDATE,
                  onError: setError,
                },
              );
              if (done) {
                onClose();
                onSaved?.();
              }
            }}
          >
            {action.busy ? "Saving…" : editing ? "Save changes" : "Define"}
          </Button>
        </div>
      }
    >
      <fieldset
        aria-label="Reviewer profile"
        disabled={action.busy}
        className="min-w-0 space-y-4 [overflow-wrap:anywhere]"
      >
        <FormErrors error={error} />

        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" errors={fieldErrors(error, "title")}>
            {(props) => (
              <TextInput
                {...props}
                value={draft.title ?? ""}
                placeholder="Commit hygiene"
                onChange={(event) =>
                  setDraft({ ...draft, title: event.target.value })
                }
              />
            )}
          </Field>
          <Field
            label="Identifier"
            errors={fieldErrors(error, "slug")}
            hint="How a rubric names it. Cannot be changed later."
          >
            {(props) => (
              <TextInput
                {...props}
                value={draft.slug ?? ""}
                disabled={editing}
                placeholder="commit-hygiene"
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

        <Field
          label="What it is for"
          errors={fieldErrors(error, "description")}
          hint="Help the planner decide when to use this reviewer."
        >
          {(props) => (
            <TextArea
              {...props}
              rows={2}
              value={draft.description ?? ""}
              placeholder="Reviews the commit history. Use for anything about process or git."
              onChange={(event) =>
                setDraft({ ...draft, description: event.target.value })
              }
            />
          )}
        </Field>

        <Field
          label="Brief"
          errors={fieldErrors(error, "brief")}
          hint="Write at least 40 characters. Describe what to check, in what order and what counts as a finding. GradeLLM adds the evidence rules."
        >
          {(props) => (
            <TextArea
              {...props}
              rows={6}
              value={draft.brief ?? ""}
              onChange={(event) =>
                setDraft({ ...draft, brief: event.target.value })
              }
            />
          )}
        </Field>

        <section className="space-y-3 border-t border-line pt-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold">
            <Icon name="controls" size={16} className="text-ink-muted" />
            Execution
          </h3>
          <Field
            label="Named sandbox"
            errors={fieldErrors(error, "sandbox_profile")}
            hint={
              <>
                {sandboxes.error ? (
                  "Could not load sandboxes. Clear this assignment or refresh the list."
                ) : !sandboxes.data ? (
                  "Loading sandboxes…"
                ) : sandboxUnavailable ? (
                  "This sandbox is unavailable. Clear the assignment or select an active, configured sandbox."
                ) : chosenSandbox ? (
                  <>
                    {PROVIDERS[chosenSandbox.provider].title} ·{" "}
                    {chosenSandbox.target} · {chosenSandbox.timeout_s}s ·{" "}
                    {chosenSandbox.memory_mb} MB · {chosenSandbox.cpus} CPU ·{" "}
                    {chosenSandbox.max_commands} commands
                  </>
                ) : (
                  "Choose an active, configured sandbox to give this reviewer a private session."
                )}{" "}
                <Link
                  href="/settings/sandboxes"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-medium text-accent hover:underline"
                >
                  {canManage ? "Manage sandboxes" : "View sandboxes"}{" "}
                  <ArrowUpRight aria-hidden size={12} className="inline" />
                </Link>
              </>
            }
          >
            {(props) => (
              <div className="flex items-center gap-2">
                {chosenSandbox && (
                  <ProviderMark provider={chosenSandbox.provider} size={32} />
                )}
                <SelectInput
                  {...props}
                  className="min-w-0 flex-1"
                  value={draft.sandbox_profile ?? ""}
                  onChange={(event) =>
                    chooseSandbox(event.target.value || null)
                  }
                >
                  <option value="">Deployment default</option>
                  {draft.sandbox_profile && !chosenSandbox && (
                    <option value={draft.sandbox_profile} disabled>
                      {initial.sandbox_title ?? "Assigned sandbox"} ·{" "}
                      {sandboxes.isLoading ? "loading" : "unavailable"}
                    </option>
                  )}
                  {sandboxes.data?.results.map((item) => (
                    <option
                      key={item.id}
                      value={item.id}
                      disabled={!item.is_active || !item.configured}
                    >
                      {item.title}
                      {!item.is_active
                        ? " · paused"
                        : !item.configured
                          ? " · needs setup"
                          : ""}
                    </option>
                  ))}
                </SelectInput>
                <Button
                  aria-label="Refresh sandboxes"
                  title="Refresh sandboxes"
                  disabled={sandboxes.isValidating}
                  onClick={() => void sandboxes.mutate()}
                >
                  <Icon name="refresh" size={15} />
                </Button>
              </div>
            )}
          </Field>
          {narrowed && (
            <p
              role="status"
              className="rounded-md bg-surface-sunken p-2 text-xs text-ink-muted"
            >
              Kept the read-only tool selection. Choose additional tools below
              if this reviewer needs to run code.
            </p>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Sandbox mode"
              errors={fieldErrors(error, "sandbox_mode")}
              hint={
                draft.sandbox_profile
                  ? "Each reviewer gets a private session. Select Deployment default to change the mode."
                  : draft.sandbox_mode === "read_only"
                    ? "Blocks local execution, writing, browser and desktop tools. Inspection and granted MCP tools remain available."
                    : draft.sandbox_mode === "isolated"
                      ? "Uses a fresh, disposable copy per reviewer. The deployment’s sandbox provider stays the same."
                      : "Shares this run’s workspace with other reviewers using the same session."
              }
            >
              {(props) => (
                <SelectInput
                  {...props}
                  value={draft.sandbox_mode}
                  disabled={Boolean(draft.sandbox_profile)}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      sandbox_mode: event.target
                        .value as GraderProfile["sandbox_mode"],
                    })
                  }
                >
                  <option value="shared">Shared</option>
                  <option value="isolated">Isolated copy</option>
                  <option value="read_only">Read-only</option>
                </SelectInput>
              )}
            </Field>
            <Field
              label="Harness"
              errors={fieldErrors(error, "harness")}
              hint={
                draft.harness === "focused"
                  ? "Up to 3 model calls per investigation. A focused lead cannot delegate."
                  : "Team settings control whether a lead can delegate. Each specialist has its own tools."
              }
            >
              {(props) => (
                <SelectInput
                  {...props}
                  value={draft.harness}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      harness: event.target.value as GraderProfile["harness"],
                    })
                  }
                >
                  <option value="standard">Standard</option>
                  <option value="focused">Focused</option>
                </SelectInput>
              )}
            </Field>
          </div>
        </section>

        <SkillGroup skills={local} held={held} onToggle={toggleSkill} />
        <SkillGroup
          mcp
          skills={servers}
          held={held}
          onToggle={toggleSkill}
          canManage={canManage}
        />
        {unavailable.map((name) => (
          <div
            key={name}
            className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-warn-soft p-3 text-xs text-warn"
          >
            <div className="min-w-0 flex-1 basis-40">
              <p className="font-medium">Unavailable grant · {name}</p>
              <p className="mt-1">
                {checked(dormantTool(name))
                  ? "This tool is inactive. If the extension resumes, the saved grant takes effect."
                  : "This inactive tool is excluded. Remove its grant to allow all remaining tools."}
              </p>
            </div>
            <Button
              onClick={() =>
                changeSkills(new Set([...held].filter((key) => key !== name)))
              }
            >
              Remove grant
            </Button>
          </div>
        ))}
        {fieldErrors(error, "skills").length > 0 && (
          <p role="alert" className="text-xs text-bad">
            {fieldErrors(error, "skills").join(" ")}
          </p>
        )}

        <div className="space-y-3 border-t border-line pt-4">
          <Field
            label="Tool access"
            errors={fieldErrors(error, "tool_allowlist")}
            hint={
              !held.size
                ? "Select a skill or MCP server before enabling tools."
                : access === "all"
                  ? "Includes all tools from these skills, including future additions. Sandbox restrictions still apply."
                  : access === "none"
                    ? "No direct tool access. The reviewer keeps its skill selections."
                    : "Only checked tools are allowed. Tools from newly selected skills start unchecked."
            }
          >
            {(props) => (
              <SelectInput
                {...props}
                value={access}
                disabled={!held.size}
                onChange={(e) => changeAccess(e.target.value as ToolAccess)}
              >
                <option value="all" disabled={wouldWiden}>
                  All tools from selected skills
                </option>
                <option value="selected">Selected tools only</option>
                <option value="none">No tools</option>
              </SelectInput>
            )}
          </Field>
          {access === "selected" && (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <TextInput
                  type="search"
                  aria-label="Find a tool"
                  className="min-w-0 flex-1 basis-40"
                  value={toolFilter}
                  placeholder="Search tools and skills"
                  onChange={(e) => setToolFilter(e.target.value)}
                />
                <Button
                  disabled={!draft.tool_allowlist?.length}
                  onClick={() => setDraft({ ...draft, tool_allowlist: [] })}
                >
                  Clear all
                </Button>
              </div>
              <div className="max-h-72 divide-y divide-line overflow-y-auto rounded-md border border-line">
                {!visibleTools.length && (
                  <p className="p-3 text-xs text-ink-muted">
                    {candidates.size
                      ? "No tools match this search."
                      : "No active tools in this selection."}
                  </p>
                )}
                {visibleTools.map(([name, skill]) => (
                  <label
                    key={name}
                    className="flex cursor-pointer items-start gap-2.5 px-3 py-2 hover:bg-surface-muted"
                  >
                    <input
                      type="checkbox"
                      aria-label={name}
                      aria-describedby={"tool-" + name}
                      className="mt-0.5 h-4 w-4 shrink-0 rounded accent-[rgb(var(--accent))]"
                      checked={checked(name)}
                      onChange={(event) =>
                        toggleTool(name, event.target.checked)
                      }
                    />
                    <span className="min-w-0">
                      <span
                        id={"tool-" + name}
                        className="flex flex-wrap items-center gap-2 text-[13px] font-medium"
                      >
                        {toolTitle(name, skill)}
                        {skill.name.startsWith("remote_") && (
                          <span className="delta bg-surface-muted text-ink-muted">
                            MCP
                          </span>
                        )}
                        {blocked(name) && (
                          <span className="text-xs text-warn">
                            Blocked in read-only mode
                          </span>
                        )}
                      </span>
                      <code className="text-[11px] text-ink-muted">{name}</code>
                    </span>
                  </label>
                ))}
              </div>
            </>
          )}
        </div>

        <section
          ref={toolPreview}
          tabIndex={-1}
          aria-label="Effective tools"
          className="space-y-2 rounded-lg border border-line bg-surface-sunken p-3"
        >
          <h3 className="flex items-center gap-2 text-[13px] font-semibold">
            <Icon name="integrity" size={16} className="text-accent" />
            Effective tools
            <span
              className="ms-auto font-normal tabular-nums text-ink-muted"
              aria-live="polite"
            >
              {effective.length} of {candidates.size} available
            </span>
          </h3>
          {effective.length ? (
            <div className="flex flex-wrap gap-1.5">
              {effective.map((name) => (
                <code
                  key={name}
                  title={name}
                  className="max-w-full rounded border border-line bg-surface px-1.5 py-0.5 text-[11px]"
                >
                  {name.startsWith("mcp_") && "MCP · "}
                  {name.startsWith("mcp_") || name.startsWith("inspect_custom_")
                    ? candidates.get(name)?.label
                    : name}
                </code>
              ))}
            </div>
          ) : (
            <p className="text-xs text-ink-muted">
              No tools granted directly to this reviewer.
            </p>
          )}
          {draft.harness === "standard" && (
            <p className="text-xs leading-relaxed text-ink-muted">
              Delegated reviewers use their own grants. Team settings control
              delegation.
            </p>
          )}
          {allowed.length > effective.length && (
            <p className="text-xs leading-relaxed text-ink-muted">
              Read-only mode blocks {allowed.length - effective.length} selected{" "}
              {allowed.length - effective.length === 1 ? "tool" : "tools"}.
              Switching to another mode restores access.
            </p>
          )}
        </section>

        <h3 className="flex items-center gap-2 border-t border-line pt-4 text-sm font-semibold">
          <Icon name="target" size={16} className="text-ink-muted" />
          Routing and limits
        </h3>

        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Runs on"
            errors={fieldErrors(error, "triggers")}
            hint="Up to 32 comma-separated keywords. Leave blank to run only when a rubric names this reviewer."
          >
            {(props) => (
              <TextInput
                {...props}
                defaultValue={(draft.triggers ?? []).join(", ")}
                placeholder="commit, history, git"
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    triggers: event.target.value
                      .split(",")
                      .map((value) => value.trim())
                      .filter(Boolean),
                  })
                }
              />
            )}
          </Field>
          <Field
            label="Step budget"
            errors={fieldErrors(error, "max_steps")}
            hint="Caps the investigation when this profile is the lead. The deployment may impose a lower limit."
          >
            {(props) => (
              <TextInput
                {...props}
                type="number"
                min={3}
                max={80}
                value={String(draft.max_steps ?? 24)}
                onChange={(event) =>
                  setDraft({ ...draft, max_steps: Number(event.target.value) })
                }
              />
            )}
          </Field>
        </div>

        <Field
          label="Model"
          errors={fieldErrors(error, "model")}
          hint="For reference only. The LangGraph worker uses its configured model for all profiles."
        >
          {(props) => (
            <TextInput
              {...props}
              value={draft.model ?? ""}
              placeholder="or-deepseek-cheap"
              onChange={(event) =>
                setDraft({ ...draft, model: event.target.value })
              }
            />
          )}
        </Field>
      </fieldset>
    </Dialog>
  );
}
