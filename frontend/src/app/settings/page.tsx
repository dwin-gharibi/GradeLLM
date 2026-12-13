"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import useSWR from "swr";

import { SceneHeader } from "@/components/extension-header";
import type { Scene } from "@/components/grading-scene";
import { Notice, RetryAction } from "@/components/notice";
import { Icon } from "@/components/icon";
import { TextInput } from "@/components/panels/form";
import { ErrorNote, Loading } from "@/components/primitives";
import { SceneExplorer } from "@/components/scene-explorer";
import { fetcher, type Me } from "@/lib/api";
import type { ConfigurationSnapshot } from "@/lib/configuration";
import {
  fieldLabel,
  groupLabel,
  help,
  sections,
  units,
} from "./configuration/catalogue";
import { matches } from "./configuration/draft";
import { WorkspacePicker } from "./workspace-picker";

const NotificationPreferences = dynamic(
  () =>
    import("@/components/panels/notification-preferences").then(
      (module) => module.NotificationPreferences,
    ),
  { loading: () => <Loading /> },
);

type Destination = {
  name: string;
  detail: string;
  icon: string;
  href: string;
  permission?: string;
};

const defaults = "/settings/configuration";
const groups: {
  id: string;
  title: string;
  scene: Scene;
  description: string;
  items: Destination[];
}[] = [
  {
    id: "grading",
    title: "Grading tools",
    scene: "rubric",
    description: "Choose what earns credit and how each answer is checked.",
    items: [
      {
        icon: "assignments",
        name: "Assignments",
        detail: "Instructions, deadlines and linked rubrics",
        href: "/settings/assignments",
        permission: "rubric.read",
      },
      {
        icon: "rubrics",
        name: "Rubrics",
        detail: "Criteria, point values and evidence weights",
        href: "/settings/rubrics",
        permission: "rubric.read",
      },
      {
        icon: "review",
        name: "Rule sets",
        detail: "Grading rules and test scenarios",
        href: "/settings/rules",
        permission: "rubric.read",
      },
      {
        icon: "tests",
        name: "Test suites",
        detail: "Test cases and execution plans",
        href: "/settings/tests",
        permission: "rubric.read",
      },
      {
        icon: "graders",
        name: "Grader agents",
        detail: "Agent instructions, tools and specialist profiles",
        href: "/settings/graders",
        permission: "rubric.read",
      },
    ],
  },
  {
    id: "workspace",
    title: "Workspace defaults",
    scene: "build",
    description:
      "Set shared policies and make exceptions for individual assignments.",
    items: [
      {
        icon: "sliders",
        name: "Configuration",
        detail: "All defaults, assignment overrides, feature flags and history",
        href: defaults,
        permission: "tenant.manage",
      },
      {
        icon: "review",
        name: "Grade policies",
        detail: "Auto-release, late penalties and resubmissions",
        href: defaults + "?section=policy",
        permission: "tenant.manage",
      },
      {
        icon: "queue",
        name: "Quotas",
        detail: "Daily budget, request limits and concurrent runs",
        href: defaults + "?section=quotas",
        permission: "tenant.manage",
      },
      {
        icon: "settings",
        name: "Workspace appearance",
        detail: "Title, dashboard, accent color and density",
        href: defaults + "?section=console",
        permission: "tenant.manage",
      },
      {
        icon: "history",
        name: "Data retention",
        detail: "Expiration and deletion of records",
        href: defaults + "?section=retention",
        permission: "tenant.manage",
      },
    ],
  },
  {
    id: "access",
    title: "Access & connections",
    scene: "access",
    description: "Check which people and services can use this workspace.",
    items: [
      {
        icon: "access",
        name: "Members & API keys",
        detail: "Roles, permissions and service accounts",
        href: "/settings/access",
        permission: "tenant.manage",
      },
      {
        icon: "gateway",
        name: "Model gateway",
        detail: "AI providers, model usage and spending",
        href: "/settings/gateway",
        permission: "analytics.read",
      },
      {
        icon: "integrations",
        name: "Integrations",
        detail: "Connections, event delivery and webhooks",
        href: "/integrations",
        permission: "analytics.read",
      },
      {
        icon: "capabilities",
        name: "Capabilities",
        detail: "Installed workers, judges and media providers",
        href: "/capabilities",
      },
      {
        icon: "audit",
        name: "Audit log",
        detail: "Changes and activity in this workspace",
        href: "/audit",
        permission: "tenant.manage",
      },
    ],
  },
  {
    id: "personal",
    title: "Personal preferences",
    scene: "profile",
    description:
      "Manage your account and customize how the console works for you.",
    items: [
      {
        icon: "profile",
        name: "Your account",
        detail: "Profile, permissions and password",
        href: "/settings/profile",
      },
      {
        icon: "sliders",
        name: "Appearance on this device",
        detail: "Color, spacing, navigation icons and motion",
        href: "#appearance",
      },
      {
        icon: "bell",
        name: "Notifications",
        detail: "Bell alerts and delivery to connectors",
        href: "#notifications",
      },
    ],
  },
];

function Directory({
  title,
  items,
  selected = false,
}: {
  title: string;
  items: Destination[];
  selected?: boolean;
}) {
  return (
    <section
      className="panel min-w-0"
      aria-label={selected ? title : undefined}
    >
      {!selected && (
        <h2 className="border-b border-line px-4 pb-3 pt-4 text-[15px] font-semibold tracking-tight sm:px-5">
          {title}
        </h2>
      )}
      <ul className="divide-y divide-line">
        {items.map((entry) => {
          const content = (
            <>
              <Icon
                name={entry.icon}
                className="shrink-0 text-accent"
                size={19}
              />
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-medium text-ink">
                  {entry.name}
                </span>
                <span className="mt-0.5 block text-xs leading-relaxed text-ink-muted">
                  {entry.detail}
                </span>
              </span>
              <Icon
                name="chevron-right"
                size={15}
                className="shrink-0 text-ink-muted"
              />
            </>
          );
          const style =
            "flex w-full items-center gap-3 px-4 py-3 text-start transition-colors hover:bg-accent-soft focus-visible:bg-accent-soft sm:px-5";
          return (
            <li key={entry.href}>
              {entry.href === "#appearance" ? (
                <button
                  type="button"
                  className={style}
                  onClick={() =>
                    window.dispatchEvent(new Event("gradellm:appearance-open"))
                  }
                >
                  {content}
                </button>
              ) : entry.href === "#notifications" ? (
                <a className={style} href={entry.href}>
                  {content}
                </a>
              ) : (
                <Link className={style} href={entry.href} prefetch={false}>
                  {content}
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export default function SettingsPage() {
  const me = useSWR<Me>("/me/", fetcher);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const searching = !!query.trim();
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  const config = useSWR<ConfigurationSnapshot>(
    searching && can("tenant.manage") ? "/configuration/config/" : null,
    fetcher,
  );

  if (me.error) return <ErrorNote error={me.error} />;
  if (!me.data) return <Loading />;

  const available = groups
    .map(({ items, ...group }) => ({
      ...group,
      items: items
        .map((entry) =>
          entry.icon === "profile" && me.data?.kind === "service_account"
            ? { ...entry, detail: "Service account and permissions" }
            : entry,
        )
        .filter(
          (entry) =>
            (entry.href !== "#notifications" || me.data?.active_tenant) &&
            (!entry.permission || can(entry.permission)),
        ),
    }))
    .filter(({ items }) => items.length);
  const fields =
    searching && can("tenant.manage")
      ? Object.entries(config.data?.fields ?? {})
          .filter(([path, schema]) =>
            matches(
              query,
              path,
              fieldLabel(path),
              units[path],
              sections[path.split(".")[0]]?.title,
              schema.description,
              help[path],
            ),
          )
          .map(([path, schema]) => {
            const [name] = path.split(".");
            return {
              name:
                groupLabel(path.split(".").slice(0, -1).join(".")) +
                " · " +
                fieldLabel(path),
              icon: sections[name]?.icon ?? "settings",
              detail:
                schema.description ??
                help[path] ??
                sections[name]?.summary ??
                path,
              href: defaults + "?field=" + encodeURIComponent(path),
            };
          })
      : [];
  const categories = available.map((group) => {
    const items = group.items.filter((entry) =>
      matches(query, group.title, entry.name, entry.detail),
    );
    const count = items.length + (group.id === "workspace" ? fields.length : 0);
    return { ...group, items, count };
  });
  const current = categories.some(
    (group) => group.id === category && group.count,
  )
    ? category
    : "all";
  const entries = categories.filter(
    (group) =>
      group.items.length && (current === "all" || group.id === current),
  );
  const total = categories.reduce((sum, group) => sum + group.count, 0);
  const summary = (count: number) =>
    `${count} ${count === 1 ? "match" : "matches"} for “${query.trim()}”.`;
  const showFields =
    fields.length > 0 && (current === "all" || current === "workspace");
  const showNotifications = entries.some((group) =>
    group.items.some((entry) => entry.href === "#notifications"),
  );

  return (
    <div className="space-y-5 [overflow-wrap:anywhere]">
      <SceneHeader scene="settings">
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <div className="mt-3 max-w-sm space-y-1">
          <p className="label">Active workspace</p>
          <WorkspacePicker me={me.data} />
        </div>
      </SceneHeader>

      <div className="flex flex-wrap gap-3">
        <div className="relative min-w-0 flex-1 basis-72">
          <Icon
            name="search"
            size={17}
            className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
          />
          <TextInput
            type="search"
            aria-label="Search settings"
            placeholder="Search all settings, tools and preferences"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setCategory("all");
            }}
            className="h-full ps-10"
          />
        </div>
        {can("tenant.manage") && (
          <Link
            href={defaults}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2 text-[13px] font-medium text-white hover:brightness-110"
          >
            <Icon name="sliders" size={16} /> Edit configuration
          </Link>
        )}
      </div>

      <SceneExplorer
        title="Explore by category"
        label="Settings categories"
        current={current}
        onSelect={setCategory}
        items={[
          {
            id: "all",
            label: "All settings",
            scene: "archive",
            description: searching
              ? summary(total)
              : "Browse the options available to your account or search for a specific setting.",
          },
          ...categories.map(
            ({ id, title, scene, description, count, items }) => ({
              id,
              label: title,
              scene,
              description: searching
                ? summary(count)
                : items.length === 1
                  ? items[0].detail
                  : description,
              disabled: count === 0,
            }),
          ),
        ]}
      />

      {config.isLoading && (
        <p role="status" className="text-sm text-ink-muted">
          Searching workspace defaults…
        </p>
      )}
      {searching && config.error && (
        <Notice
          tone="warning"
          title="Workspace defaults could not be searched."
          action={
            <RetryAction
              onRetry={() => void config.mutate()}
              busy={config.isValidating}
            />
          }
        >
          You can still open the settings listed below.
        </Notice>
      )}
      {!total && !config.isLoading && (
        <div className="panel p-6 text-sm text-ink-muted">
          No settings found.{" "}
          <button
            className="font-medium text-accent underline"
            type="button"
            onClick={() => setQuery("")}
          >
            Clear search
          </button>
        </div>
      )}
      <div
        className={
          "grid min-w-0 items-start gap-4" +
          (entries.length + Number(showFields) > 1 ? " lg:grid-cols-2" : "")
        }
      >
        {entries.map((group) => (
          <Directory
            key={group.id}
            title={group.title}
            items={group.items}
            selected={current !== "all"}
          />
        ))}
        {showFields && (
          <Directory title="Matching workspace defaults" items={fields} />
        )}
      </div>
      {showNotifications && me.data.active_tenant && (
        <div id="notifications" className="scroll-mt-6">
          <NotificationPreferences
            readOnly={me.data.kind === "service_account"}
          />
        </div>
      )}
    </div>
  );
}
