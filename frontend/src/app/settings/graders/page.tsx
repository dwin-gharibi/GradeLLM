"use client";
import dynamic from "next/dynamic";

import { useEffect, useState } from "react";
import {
  Cable,
  FilePenLine,
  FileSearch,
  FlaskConical,
  FolderOpen,
  Monitor,
  PanelsTopLeft,
  Puzzle,
  Terminal,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import useSWR from "swr";
import clsx from "clsx";

import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { Button, TextInput, SelectInput } from "@/components/panels/form";
import { Icon } from "@/components/icon";
import { useSettingsList } from "@/lib/use-settings-list";
const GraderEditor = dynamic(
  () => import("@/components/panels/grader-editor").then((m) => m.GraderEditor),
  { loading: () => <Loading /> },
);
import { ExtensionHeader } from "@/components/extension-header";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import {
  api,
  fetcher,
  type Me,
  type GraderPreview,
  type GraderProfile,
  type SkillDescription,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";

const REVALIDATE = [
  (key: string) =>
    key.startsWith("/graders/") || key.startsWith("/sandbox-profiles/"),
];

const RISK_TONE: Record<string, string> = {
  none: "bg-surface-muted text-ink-muted",
  elevated: "bg-warn-soft text-warn",
  high: "bg-bad-soft text-bad",
};

const SANDBOX = {
  shared: "Shared",
  isolated: "Isolated copy",
  read_only: "Read-only",
};
const HARNESS = { standard: "Standard", focused: "Focused" };

function toolPolicy(profile: GraderProfile | GraderPreview) {
  if (profile.tool_allowlist == null) return "All skill tools";
  return profile.tool_allowlist.length ? "Selected tools" : "No tools";
}

export default function GradersPage() {
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (name: string) =>
    permissions.includes("*") || permissions.includes(name);
  const profiles = useSettingsList<GraderProfile>("/graders/");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [sandbox, setSandbox] = useState("");
  const catalogue = useSWR<{
    skills: SkillDescription[];
    built_in: Partial<GraderProfile>[];
  }>("/skills/", fetcher);

  const [editing, setEditing] = useState<Partial<GraderProfile> | null>(null);

  const canWrite = can("rubric.write");
  useEffect(() => {
    if (!canWrite) return;
    const url = new URL(window.location.href);
    const id = url.searchParams.get("newSandbox");
    if (!id) return;
    url.searchParams.delete("newSandbox");
    window.history.replaceState(window.history.state, "", url);
    setEditing({ sandbox_profile: id, sandbox_mode: "isolated" });
  }, [canWrite]);

  if (profiles.error || catalogue.error)
    return <ErrorNote error={profiles.error ?? catalogue.error} />;
  if (!profiles.data || !catalogue.data) return <Loading />;
  const extensionNames = new Map<string, string>();
  for (const skill of catalogue.data.skills) {
    if (skill.name.startsWith("remote_") || skill.name.startsWith("custom_")) {
      for (const name of skill.tools) extensionNames.set(name, skill.label);
    }
  }
  const shown = profiles.data.results.filter(
    (profile) =>
      (!status || profile.is_active === (status === "active")) &&
      (!sandbox || profile.sandbox_mode === sandbox) &&
      [
        profile.title,
        profile.slug,
        profile.description,
        profile.harness,
        profile.sandbox_mode,
        profile.sandbox_title,
        SANDBOX[profile.sandbox_mode],
        toolPolicy(profile),
        ...profile.tools.map((tool) => extensionNames.get(tool)),
        ...profile.skills,
        ...profile.tools,
        ...profile.triggers,
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );

  return (
    <div className="space-y-6 [overflow-wrap:anywhere]">
      <ExtensionHeader
        scene="team"
        title="Grader agents"
        actions={
          <>
            {can("rubric.write") && (
              <Button tone="primary" onClick={() => setEditing({})}>
                <Icon name="plus" size={15} /> Define a reviewer
              </Button>
            )}
            <Link className="px-2 text-accent hover:underline" href="/skills">
              Explore Skill Lab
            </Link>
            <Link
              className="px-2 text-accent hover:underline"
              href="/settings/sandboxes"
            >
              Sandboxes
            </Link>
          </>
        }
      >
        <Link href="/settings" className="text-accent hover:underline">
          Settings
        </Link>{" "}
        · Create a lead agent or a specialist subagent. Each profile has its own
        instructions, skills, MCP tools and execution limits.
      </ExtensionHeader>

      {(can("tenant.manage") || can("rubric.write")) && (
        <Card
          title="Agent team"
          subtitle="Team settings govern delegation for standard leads. Focused leads work alone."
        >
          <div className="flex flex-wrap items-center gap-2">
            {can("tenant.manage") && (
              <Link
                href="/settings/configuration?section=agents"
                className="rounded-md bg-accent px-3 py-2 text-[13px] font-medium text-white hover:brightness-110"
              >
                Configure team
              </Link>
            )}
            {can("rubric.write") && (
              <>
                <Button
                  onClick={() =>
                    setEditing({
                      slug: "web-review",
                      title: "Web reviewer",
                      description:
                        "Tests forms, visible feedback and mobile layout on a submitted page.",
                      skills: ["read", "inspect", "browser"],
                      brief:
                        "Use test_browser on the submitted HTML page at 375 and 1280 pixels. Exercise the primary form with sample data. Report observed feedback, blocked requests and overflow, with concrete evidence.",
                      triggers: ["browser", "web", "form", "responsive"],
                    })
                  }
                >
                  New browser reviewer
                </Button>
                <Button
                  onClick={() =>
                    setEditing({
                      slug: "gui-review",
                      title: "Desktop reviewer",
                      description:
                        "Tests the submitted Python graphical interface in a private desktop.",
                      skills: ["read", "execute", "desktop"],
                      brief:
                        "Open the Python GUI with the desktop tool. Record screenshots of the initial state and the main interaction. Report the window title and any launch errors. Cite only verifiable observations.",
                      triggers: ["gui", "desktop", "tkinter"],
                    })
                  }
                >
                  New desktop reviewer
                </Button>
              </>
            )}
          </div>
        </Card>
      )}
      <Card
        title={"Workspace reviewers · " + profiles.data.count}
        subtitle="An active profile with the same identifier as a built-in reviewer replaces it."
      >
        {profiles.data.results.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-2">
            <div className="min-w-0 flex-1 basis-52">
              <TextInput
                type="search"
                aria-label="Find reviewers"
                placeholder="Find by name, skill, tool or harness"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <div className="min-w-0 grow sm:grow-0">
              <SelectInput
                aria-label="Filter by sandbox"
                value={sandbox}
                onChange={(event) => setSandbox(event.target.value)}
              >
                <option value="">All sandboxes</option>
                {Object.entries(SANDBOX).map(([key, label]) => (
                  <option key={key} value={key}>
                    {label}
                  </option>
                ))}
              </SelectInput>
            </div>
            <div className="min-w-0 grow sm:grow-0">
              <SelectInput
                aria-label="Reviewer status"
                value={status}
                onChange={(event) => setStatus(event.target.value)}
              >
                <option value="">All reviewers</option>
                <option value="active">Active</option>
                <option value="paused">Paused</option>
              </SelectInput>
            </div>
          </div>
        )}
        {shown.length === 0 ? (
          <Empty>
            {profiles.data.count
              ? "No reviewers match these filters."
              : "No workspace reviewers yet. Start from a built-in profile below."}
          </Empty>
        ) : (
          <ul className="divide-y divide-line">
            {shown.map((profile) => (
              <ProfileRow
                key={profile.id}
                profile={profile}
                extensionNames={extensionNames}
                editable={can("rubric.write")}
                onEdit={() => setEditing(profile)}
              />
            ))}
          </ul>
        )}
      </Card>

      <Card
        title="The built-in three"
        subtitle="Copy a built-in profile to customize its instructions and tools."
      >
        <ul className="divide-y divide-line">
          {catalogue.data.built_in.map((builtin) => (
            <li key={builtin.slug} className="flex items-start gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-medium">{builtin.title}</p>
                <p className="mt-0.5 text-[12px] leading-relaxed text-ink-muted">
                  {builtin.description}
                </p>
                <p className="mt-1 flex flex-wrap gap-1">
                  {(builtin.skills ?? []).map((skill) => (
                    <span
                      key={skill}
                      className="delta bg-surface-muted text-ink-muted"
                    >
                      {skill}
                    </span>
                  ))}
                </p>
              </div>
              {can("rubric.write") && (
                <Button
                  onClick={() =>
                    setEditing({
                      ...builtin,
                      slug: `${builtin.slug}-custom`,
                      title: `${builtin.title} (custom)`,
                    })
                  }
                >
                  <Icon name="copy" size={15} /> Copy
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Card>

      <GrantLibrary
        skills={catalogue.data.skills}
        canManage={can("tenant.manage")}
        onStart={can("rubric.write") ? setEditing : undefined}
      />

      {editing && (
        <GraderEditor
          key={editing.id ?? editing.slug ?? "new"}
          open
          initial={editing}
          skills={catalogue.data.skills}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setStatus("");
            setSandbox("");
            setQuery("");
          }}
        />
      )}
    </div>
  );
}

const GRANT_GROUPS = [
  { id: "core", title: "Core skills", icon: "skills" },
  { id: "custom", title: "Workspace inspections", icon: "evidence" },
  { id: "remote", title: "MCP servers", icon: "connections" },
] as const;

function grantGroup(skill: SkillDescription) {
  if (skill.name.startsWith("remote_")) return "remote";
  if (skill.name.startsWith("custom_")) return "custom";
  return "core";
}

const SKILL_ICONS: Record<string, LucideIcon> = {
  read: FolderOpen,
  inspect: FileSearch,
  execute: Terminal,
  browser: PanelsTopLeft,
  desktop: Monitor,
  probe: FlaskConical,
  edit: FilePenLine,
};

function GrantLibrary({
  skills,
  canManage,
  onStart,
}: {
  skills: SkillDescription[];
  canManage: boolean;
  onStart?: (draft: Partial<GraderProfile>) => void;
}) {
  const [query, setQuery] = useState("");
  const [risk, setRisk] = useState("");
  const [group, setGroup] = useState("all");
  const matches = skills.filter(
    (skill) =>
      (!risk || skill.risk === risk) &&
      [
        skill.name,
        skill.label,
        skill.detail,
        ...skill.tools,
        ...(skill.tool_specs ?? []).flatMap((spec) => [
          spec.title,
          spec.summary,
        ]),
      ]
        .join(" ")
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const groups = GRANT_GROUPS.map((category) => ({
    ...category,
    rows: matches.filter((skill) => grantGroup(skill) === category.id),
  }));
  const visible = groups.filter(
    (category) =>
      (group === "all" || group === category.id) && category.rows.length > 0,
  );

  function startWith(skill: SkillDescription) {
    const grants = new Set<string>();
    function include(name: string) {
      if (grants.has(name)) return;
      grants.add(name);
      for (const required of skills.find((item) => item.name === name)
        ?.requires ?? []) {
        include(required);
      }
    }
    include(skill.name);
    onStart?.({ skills: [...grants] });
  }

  return (
    <Card
      title="What a reviewer can be granted"
      subtitle="Open a skill to review its tools, prerequisites and risks before adding it to a reviewer."
      action={
        canManage && (
          <Link
            href="/extensions"
            className="inline-flex items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
          >
            <Icon name="extensions" size={15} /> Manage extensions
          </Link>
        )
      }
    >
      <div className="flex flex-wrap gap-2">
        <div className="min-w-0 flex-1 basis-56">
          <TextInput
            aria-label="Search grants"
            type="search"
            value={query}
            placeholder="Find a skill, tool or server"
            onChange={(event) => setQuery(event.target.value)}
          />
        </div>
        <div className="min-w-0 grow sm:grow-0">
          <SelectInput
            aria-label="Filter by risk"
            value={risk}
            onChange={(event) => setRisk(event.target.value)}
          >
            <option value="">All risk levels</option>
            <option value="none">No elevated risk</option>
            <option value="elevated">Elevated risk</option>
            <option value="high">High risk</option>
          </SelectInput>
        </div>
      </div>
      <div
        role="group"
        aria-label="Grant categories"
        className="mt-2 flex flex-wrap gap-1"
      >
        {[
          { id: "all", title: "All", icon: "integrations", rows: matches },
          ...groups,
        ].map(({ id, title, icon, rows }) => (
          <button
            key={id}
            type="button"
            onClick={() => setGroup(id)}
            aria-pressed={group === id}
            className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium text-ink-muted hover:bg-surface-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
          >
            <Icon name={icon} size={15} /> {title}
            <span className="tabular-nums">{rows.length}</span>
          </button>
        ))}
      </div>
      {visible.length === 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 text-[13px] text-ink-muted">
          {query.trim() || risk ? (
            <>
              <p>No grants match these filters.</p>
              <Button
                onClick={() => {
                  setQuery("");
                  setRisk("");
                  setGroup("all");
                }}
              >
                Clear filters
              </Button>
            </>
          ) : (
            <p>
              {group === "remote"
                ? "No active MCP servers."
                : "No active workspace inspections."}{" "}
              {canManage ? (
                <Link
                  href="/extensions"
                  className="text-accent hover:underline"
                >
                  {group === "remote" ? "Connect MCP" : "Create an inspection"}
                </Link>
              ) : (
                "Ask your workspace administrator to add an extension."
              )}
            </p>
          )}
        </div>
      )}
      {visible.map((category) => (
        <div key={category.id} className="mt-5">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
            <h3 className="label">{category.title}</h3>
            <span className="label">Risk</span>
          </div>
          <div className="divide-y divide-line">
            {category.rows.map((skill) => {
              const Glyph =
                SKILL_ICONS[skill.name] ??
                (category.id === "remote" ? Cable : Puzzle);
              return (
                <details key={skill.name} className="disclosure-row">
                  <summary>
                    <Glyph size={17} className="text-ink-muted" aria-hidden />
                    <span className="disclosure-heading">
                      <span>{skill.label}</span>
                      <span className="disclosure-note">
                        {skill.tools.length}{" "}
                        {skill.tools.length === 1 ? "tool" : "tools"}
                      </span>
                    </span>
                    <span className="inline-flex w-16 shrink-0 justify-end">
                      <span className={clsx("delta", RISK_TONE[skill.risk])}>
                        {skill.risk}
                      </span>
                    </span>
                  </summary>
                  <div className="disclosure-body space-y-3 text-[13px] leading-relaxed text-ink-muted sm:ps-7">
                    <p className="max-w-prose">{skill.detail}</p>
                    {skill.requires.length > 0 && (
                      <p className="text-xs font-medium text-ink">
                        Requires{" "}
                        {skill.requires
                          .map(
                            (name) =>
                              skills.find((item) => item.name === name)
                                ?.label ?? name,
                          )
                          .join(" + ")}
                      </p>
                    )}
                    <dl className="space-y-3 border-s-2 border-line ps-3">
                      {skill.tools.map((tool) => {
                        const spec = skill.tool_specs?.find(
                          (item) => item.name === tool,
                        );
                        return (
                          <div key={tool}>
                            <dt className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                              {spec && spec.title !== skill.label && (
                                <span className="font-medium text-ink">
                                  {spec.title}
                                </span>
                              )}
                              <code className="text-[11.5px]">{tool}</code>
                            </dt>
                            <dd className="max-w-prose text-xs leading-relaxed">
                              {spec && spec.summary !== skill.detail
                                ? spec.summary
                                : skill.label}
                              {spec?.requires_sandbox && (
                                <span className="block font-medium">
                                  Requires a sandbox
                                </span>
                              )}
                            </dd>
                          </div>
                        );
                      })}
                    </dl>
                    {onStart && (
                      <Button onClick={() => startWith(skill)}>
                        <Icon name="graders" size={15} /> Create reviewer with
                        this {category.id === "remote" ? "server" : "skill"}
                      </Button>
                    )}
                  </div>
                </details>
              );
            })}
          </div>
        </div>
      ))}
    </Card>
  );
}

function ProfileRow({
  profile,
  extensionNames,
  editable,
  onEdit,
}: {
  profile: GraderProfile;
  extensionNames: Map<string, string>;
  editable: boolean;
  onEdit: () => void;
}) {
  const action = useAction<unknown>();
  const [removing, setRemoving] = useState(false);
  const [preview, setPreview] = useState(false);
  const mcp = profile.tools.filter((tool) => tool.startsWith("mcp_")).length;

  const items = [
    { id: "edit", label: "Edit…", run: onEdit },
    {
      id: "preview",
      label: "Preview its prompt",
      hint: "Read the instructions the agent would receive without starting a run.",
      run: () => setPreview(true),
    },
    {
      id: "pause",
      label: profile.is_active ? "Pause" : "Resume",
      hint: profile.is_active
        ? "Keep this profile and pause its use in new plans."
        : "Make this reviewer available to the planner again.",
      run: () =>
        action.run(
          () => api.updateGrader(profile.id, { is_active: !profile.is_active }),
          {
            success: profile.is_active ? "Paused." : "Resumed.",
            failure: "Could not update the reviewer",
            revalidate: REVALIDATE,
          },
        ),
    },
    {
      id: "delete",
      label: "Delete…",
      tone: "danger" as const,
      run: () => setRemoving(true),
    },
  ];

  return (
    <li className="flex items-start gap-3 py-3">
      <span
        aria-hidden
        className={clsx(
          "mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full",
          profile.is_active ? "bg-ok" : "bg-ink-faint",
        )}
      />
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-baseline gap-2">
          <span className="text-[13px] font-medium">{profile.title}</span>
          <code className="font-mono text-[11.5px] text-ink-faint">
            {profile.slug}
          </code>
          <span className={clsx("delta", RISK_TONE[profile.risk])}>
            Risk · {profile.risk}
          </span>
          {!profile.is_active && (
            <span className="delta bg-surface-muted text-ink-muted">
              paused
            </span>
          )}
        </p>
        <p className="mt-0.5 line-clamp-2 text-[12px] leading-relaxed text-ink-muted">
          {profile.description}
        </p>
        <div className="mt-2.5 flex flex-wrap gap-x-3 gap-y-1.5 text-xs font-medium text-ink-muted">
          <span className="inline-flex items-center gap-1.5">
            <Icon name="plugins" size={14} />{" "}
            {profile.sandbox_title ? (
              <>Private · {profile.sandbox_title}</>
            ) : (
              <>{SANDBOX[profile.sandbox_mode ?? "shared"]} sandbox</>
            )}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Icon name="pipelines" size={14} />{" "}
            {HARNESS[profile.harness ?? "standard"]} harness
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Icon name="controls" size={14} /> {toolPolicy(profile)}
          </span>
          {mcp > 0 && (
            <span className="inline-flex items-center gap-1.5 text-accent">
              <Icon name="connections" size={14} /> {mcp} MCP{" "}
              {mcp === 1 ? "tool" : "tools"}
            </span>
          )}
        </div>
        <p className="mt-2 flex flex-wrap gap-1 text-xs text-ink-muted">
          {profile.tools.length
            ? profile.tools.map((tool) => (
                <code
                  key={tool}
                  title={tool}
                  className="max-w-full rounded bg-surface-muted px-1.5 py-0.5 text-[11px]"
                >
                  {extensionNames.get(tool) ?? tool}
                </code>
              ))
            : "No effective tools"}
        </p>
        <p className="mt-2 text-xs leading-relaxed text-ink-muted">
          {profile.model_call_limit && (
            <>Up to {profile.model_call_limit} model calls · </>
          )}
          {profile.max_steps} steps ·{" "}
          {profile.triggers.length
            ? `runs on ${profile.triggers.join(", ")}`
            : "runs only when a rubric names it"}
        </p>
      </div>
      <Menu
        items={editable ? items : items.filter((item) => item.id === "preview")}
        label={`Actions for ${profile.title}`}
      />

      <PreviewDialog
        open={preview}
        onClose={() => setPreview(false)}
        profile={profile}
      />

      <ConfirmDialog
        open={removing}
        onClose={() => setRemoving(false)}
        tone="danger"
        confirmLabel="Delete reviewer"
        busy={action.busy}
        title={`Delete ${profile.title}?`}
        description="The planner can no longer select this reviewer for new runs."
        consequence="Existing grades keep their evidence, including this reviewer’s findings."
        onConfirm={async () => {
          await action.run(() => api.deleteGrader(profile.id), {
            success: "Deleted.",
            failure: "Could not delete the reviewer",
            revalidate: REVALIDATE,
          });
          setRemoving(false);
        }}
      />
    </li>
  );
}

function PreviewDialog({
  open,
  onClose,
  profile,
}: {
  open: boolean;
  onClose: () => void;
  profile: GraderProfile;
}) {
  const preview = useSWR<GraderPreview>(
    open ? `/graders/${profile.id}/preview/` : null,
    fetcher,
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="lg"
      title={`${profile.title} — prompt preview`}
      description="Review the instructions and tools available to this profile before a run."
    >
      {preview.error ? (
        <ErrorNote error={preview.error} />
      ) : !preview.data ? (
        <Loading />
      ) : (
        <div className="space-y-3 text-[12.5px]">
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 [overflow-wrap:anywhere]">
            <dt className="label">Sandbox</dt>
            <dd className="text-ink-muted">
              {(preview.data.sandbox_title ?? profile.sandbox_title) ||
                SANDBOX[preview.data.sandbox_mode ?? "shared"]}
            </dd>
            <dt className="label">Harness</dt>
            <dd className="text-ink-muted">
              {HARNESS[preview.data.harness ?? "standard"]}
              {preview.data.model_call_limit && (
                <>
                  {" "}
                  · up to {preview.data.model_call_limit} model calls · no
                  delegation
                </>
              )}
            </dd>
            <dt className="label">Tool access</dt>
            <dd className="text-ink-muted">{toolPolicy(preview.data)}</dd>
            <dt className="label">Tools</dt>
            <dd className="font-mono text-ink-muted">
              {preview.data.tools.join(" · ") || "none"}
            </dd>
            <dt className="label">Model</dt>
            <dd className="font-mono text-ink-muted">{preview.data.model}</dd>
            <dt className="label">Budget</dt>
            <dd className="text-ink-muted">{preview.data.max_steps} steps</dd>
            <dt className="label">Runs when</dt>
            <dd className="text-ink-muted">
              {Array.isArray(preview.data.runs_when)
                ? preview.data.runs_when.join(", ")
                : preview.data.runs_when}
            </dd>
          </dl>
          <div>
            <p className="label pb-1">System prompt</p>
            <pre className="max-h-80 overflow-auto whitespace-pre-wrap [overflow-wrap:anywhere] rounded-lg border border-line bg-surface-sunken p-3 font-mono text-[11.5px] leading-relaxed text-ink-muted">
              {preview.data.system_prompt}
            </pre>
          </div>
          <p className="text-[11.5px] text-ink-faint">
            GradeLLM adds the second section to every reviewer’s prompt. A
            profile cannot drop it.
          </p>
        </div>
      )}
    </Dialog>
  );
}
