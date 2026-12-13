"use client";

import Link from "next/link";
import {
  ArrowLeftRight,
  BookOpenText,
  Container,
  MessageSquareText,
  PanelLeftClose,
  PanelLeftOpen,
  type LucideIcon,
} from "lucide-react";
import { usePathname } from "next/navigation";
import clsx from "clsx";
import { useEffect, useState } from "react";

import { NotificationBell } from "@/components/notifications";
import { Mark } from "@/components/primitives";
import { Appearance, type useAppearance } from "@/components/appearance";
import { ThemeToggle } from "@/components/theme";
import { auth, type Me } from "@/lib/api";

import { canGradeWork } from "./cohort-controls";
import { Icon } from "@/components/icon";
import { useWorkspaceView } from "@/components/workspace-view";
import "./navigation.css";

export type NavItem = {
  href: string;
  label: string;
  icon: string;
  detail: string;
  shortcut?: string;
  permission?: "rubric.read" | "tenant.manage";
};

type NavGroup = { id: string; title: string; links: NavItem[] };

const GROUPS: NavGroup[] = [
  {
    id: "Workspace",
    title: "Workspace",
    links: [
      {
        href: "/",
        label: "Dashboard",
        icon: "dashboard",
        detail: "Activity and workspace totals",
        shortcut: "g d",
      },
      {
        href: "/grade",
        label: "Grade work",
        icon: "paper",
        detail: "Start with a question, solution or submission",
      },
      {
        href: "/judge",
        label: "Judge anything",
        icon: "judge",
        detail: "Ask the panel without creating a run",
      },
      {
        href: "/runs",
        label: "Grading runs",
        icon: "runs",
        detail: "Track progress and inspect results",
        shortcut: "g r",
      },
      {
        href: "/review",
        label: "Review queue",
        icon: "review",
        detail: "Check held grades before release",
        shortcut: "g q",
      },
      {
        href: "/search",
        label: "Search",
        icon: "search",
        detail: "Find work, learners and evidence",
        shortcut: "g s",
      },
    ],
  },
  {
    id: "Coursework",
    title: "Coursework",
    links: [
      {
        href: "/assignments",
        label: "Assignments",
        icon: "assignments",
        detail: "Browse questions and deadlines",
      },
      {
        href: "/submissions",
        label: "Submissions",
        icon: "submissions",
        detail: "Inspect files and imported attempts",
        shortcut: "g u",
      },
      {
        href: "/learners",
        label: "Learners",
        icon: "learners",
        detail: "Open a student portfolio",
        shortcut: "g l",
      },
      {
        href: "/rubrics",
        label: "Rubrics",
        icon: "rubrics",
        detail: "Compare criteria, weights and versions",
      },
      {
        href: "/settings/tests",
        label: "Tests",
        icon: "tests",
        detail: "Define test suites and expected results",
      },
      {
        href: "/settings/rules",
        label: "Rules",
        icon: "controls",
        detail: "Edit grading rule sets",
      },
    ],
  },
  {
    id: "Analysis",
    title: "Results",
    links: [
      {
        href: "/compare",
        label: "Compare runs",
        icon: "compare",
        detail: "See which criteria and scores changed",
      },
      {
        href: "/evidence",
        label: "Evidence",
        icon: "evidence",
        detail: "Explore findings across runs",
        shortcut: "g e",
      },
      {
        href: "/integrity",
        label: "Academic integrity",
        icon: "integrity",
        detail: "Check similarity and provenance",
      },
      {
        href: "/flags",
        label: "Red flags",
        icon: "flags",
        detail: "Investigate flagged work",
      },
      {
        href: "/scoreboards",
        label: "Scoreboards",
        icon: "scoreboards",
        detail: "Share released results",
      },
      {
        href: "/exports",
        label: "Imports and exports",
        icon: "exports",
        detail: "Import data or download grades and archives",
        shortcut: "g x",
      },
    ],
  },
  {
    id: "Tools",
    title: "Agents & tools",
    links: [
      {
        href: "/judges",
        label: "Judges",
        icon: "judges",
        detail: "Manage presets and check reliability",
        shortcut: "g j",
      },
      {
        href: "/settings/graders",
        label: "Grader agents",
        icon: "graders",
        detail: "Define reviewers, skills and tool access",
        permission: "rubric.read",
      },
      {
        href: "/settings/sandboxes",
        label: "Sandboxes",
        icon: "sandboxes",
        detail: "Inspect isolated execution environments",
        permission: "rubric.read",
      },
      {
        href: "/skills",
        label: "Skill Lab",
        icon: "skills",
        detail: "Try a skill on sample work",
        permission: "rubric.read",
      },
      {
        href: "/plugins",
        label: "Plugin Library",
        icon: "plugins",
        detail: "Browse tools, workers and judges",
        permission: "rubric.read",
      },
      {
        href: "/extensions",
        label: "Custom extensions",
        icon: "extensions",
        detail: "Manage skills, plugins and MCP servers",
        permission: "tenant.manage",
      },
    ],
  },
  {
    id: "Operations",
    title: "Operations",
    links: [
      {
        href: "/pipelines",
        label: "Pipelines",
        icon: "pipelines",
        detail: "Configure grading steps",
        permission: "rubric.read",
      },
      {
        href: "/queue",
        label: "Worker queue",
        icon: "queue",
        detail: "Track pending and active jobs",
        shortcut: "g o",
      },
      {
        href: "/integrations",
        label: "Integrations",
        icon: "integrations",
        detail: "Browse connectors and import work",
        shortcut: "g i",
      },
      {
        href: "/settings/gateway",
        label: "Model gateway",
        icon: "gateway",
        detail: "Configure providers and spending",
        shortcut: "g m",
      },
      {
        href: "/capabilities",
        label: "Capabilities",
        icon: "capabilities",
        detail: "See what this installation supports",
      },
    ],
  },
  {
    id: "Administration",
    title: "Administration",
    links: [
      {
        href: "/settings",
        label: "Settings",
        icon: "settings",
        detail: "Workspace preferences and setup",
        shortcut: "g ,",
      },
      {
        href: "/settings/configuration",
        label: "Configuration",
        icon: "sliders",
        detail: "Organization and assignment settings",
        shortcut: "g c",
      },
      {
        href: "/settings/access",
        label: "Access",
        icon: "access",
        detail: "Members, roles and API keys",
      },
      {
        href: "/audit",
        label: "Audit log",
        icon: "audit",
        detail: "See who changed what and when",
      },
      {
        href: "/settings/profile",
        label: "Your account",
        icon: "profile",
        detail: "Password, workspace and notifications",
      },
      {
        href: "/docs",
        label: "Documentation",
        icon: "docs",
        detail: "How-to guides, API help and examples",
      },
    ],
  },
];

export function navigationGroups(me?: Me) {
  const permissions = me?.permissions ?? me?.scopes ?? [];
  const can = (permission: string) =>
    permissions.includes("*") || permissions.includes(permission);
  return GROUPS.map((group) => ({
    ...group,
    links: group.links.filter((item) =>
      item.href === "/grade"
        ? canGradeWork(can)
        : !item.permission || can(item.permission),
    ),
  }));
}

const pageIcons: Record<string, LucideIcon> = {
  sandboxes: Container,
  docs: BookOpenText,
  judge: MessageSquareText,
  exports: ArrowLeftRight,
};

export function NavigationIcon({ name }: { name: string }) {
  const Glyph = pageIcons[name];
  return Glyph ? (
    <Glyph className="nav-glyph" size={17} strokeWidth={1.75} aria-hidden />
  ) : (
    <Icon name={name} size={17} />
  );
}

export const OPEN_COMMANDS = "gradellm:open-commands";

export function Nav({
  me,
  appearance,
}: {
  me?: Me;
  appearance?: ReturnType<typeof useAppearance>;
}) {
  const workspaceTitle = me?.console?.workspace_title;
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const [modifier, setModifier] = useState("Ctrl");
  const [hint, setHint] = useState<{ label: string; top: number }>();

  const view = useWorkspaceView(me, "navigation", navDefaults, readNav);
  const { pins, closed, folded } = view.value;
  const groups = navigationGroups(me);
  const all = groups.flatMap((g) => g.links);
  const active = all.find(
    (link) =>
      pathname === link.href ||
      (link.href === "/rubrics" && pathname === "/settings/rubrics") ||
      (link.href === "/assignments" && pathname === "/settings/assignments") ||
      (!["/", "/settings", "/judge"].includes(link.href) &&
        pathname.startsWith(link.href + "/")),
  );
  const pinned = pins
    .map((href) => all.find((item) => item.href === href))
    .filter((item): item is NavItem => !!item);
  const org = me?.tenants?.find((t) => t.slug === me.active_tenant);
  const workspace =
    workspaceTitle || org?.name || me?.active_tenant || "Workspace";
  const pin = active && pins.includes(active.href);
  const togglePin = active && (
    <button
      type="button"
      aria-pressed={!!pin}
      disabled={!view.ready}
      aria-label={"Pin " + active.label}
      title={(pin ? "Unpin " : "Pin ") + active.label}
      onClick={() =>
        view.save({ ...view.value, pins: toggle(pins, active.href) })
      }
      className="tool-icon aria-pressed:bg-accent-soft aria-pressed:text-accent"
    >
      <Icon name="pin" className={pin ? "fill-current" : ""} />
    </button>
  );
  useEffect(() => {
    setOpen(false);
    setHint(undefined);
  }, [pathname, folded]);
  useEffect(() => {
    if (/Mac|iPhone|iPad/.test(navigator.platform)) setModifier("⌘");
    const wide = window.matchMedia("(min-width: 1024px)");
    function closeDrawer() {
      if (wide.matches) setOpen(false);
    }
    wide.addEventListener("change", closeDrawer);
    return () => wide.removeEventListener("change", closeDrawer);
  }, []);
  useEffect(() => {
    if (!view.ready) return;
    const menu = document.querySelector("#workspace-sections nav");
    const link = menu?.querySelector<HTMLElement>(
      'ul:not([hidden]) [aria-current="page"]',
    );
    if (!menu || !link || !menu.clientHeight) return;
    const bounds = menu.getBoundingClientRect();
    const item = link.getBoundingClientRect();
    if (item.top < bounds.top) menu.scrollTop += item.top - bounds.top;
    else if (item.bottom > bounds.bottom)
      menu.scrollTop += item.bottom - bounds.bottom;
  }, [pathname, view.ready, folded, pins, open]);
  useEffect(() => {
    if (!open) return;
    const rail = document.getElementById("workspace-sections");
    const activeLink = rail?.querySelector<HTMLElement>(
      'ul:not([hidden]) [aria-current="page"], [data-active-group="true"][aria-expanded="false"]',
    );
    (activeLink ?? rail?.querySelector<HTMLElement>(".org-link"))?.focus();
  }, [open]);

  function closeSections() {
    setOpen(false);
    document.getElementById("sections-toggle")?.focus();
  }

  function showLabel(item: NavItem, node: HTMLAnchorElement) {
    if (!folded || open) return;
    const box = node.getBoundingClientRect();
    setHint({ label: item.label, top: box.top + box.height / 2 });
  }
  const finder = (
    <button
      type="button"
      onClick={() => {
        setOpen(false);
        window.dispatchEvent(new Event(OPEN_COMMANDS));
      }}
      title="Open command palette"
      aria-label="Open command palette"
      aria-keyshortcuts="Control+K Meta+K"
      aria-haspopup="dialog"
      className="finder"
    >
      <Icon name="search" size={16} />
      <span className="hidden truncate lg:block">Command palette</span>
      <kbd
        aria-hidden="true"
        dir="ltr"
        data-shortcut={`${modifier} K`}
        className="ms-auto hidden before:content-[attr(data-shortcut)] lg:block"
      />
    </button>
  );
  return (
    <>
      <div className="workbar">
        <button
          id="sections-toggle"
          aria-controls="workspace-sections"
          aria-expanded={open}
          aria-label="Sections"
          type="button"
          className="tool-icon lg:!hidden"
          onClick={() => setOpen(!open)}
          onKeyDown={(event) => {
            if (event.key === "Escape" && open) closeSections();
          }}
        >
          <Icon name={open ? "close" : "menu"} size={21} />
        </button>
        <div className="lg:hidden">
          <Wordmark />
        </div>
        <div className="hidden min-w-0 items-center gap-3 text-sm lg:flex">
          <Link href="/" aria-label="Home" className="hover:text-accent">
            <Icon name="dashboard" />
          </Link>
          <span className="hidden max-w-44 truncate text-ink-muted xl:block">
            {groups.find((group) =>
              group.links.some((item) => item.href === active?.href),
            )?.title ?? workspace}
          </span>
          <Icon
            name="chevron-right"
            size={15}
            className="shrink-0 text-ink-faint rtl:rotate-180"
          />
          <strong className="truncate font-semibold">
            {active?.label ?? "Workspace"}
          </strong>
          {togglePin}
        </div>
        {finder}
        <NotificationBell />
        {appearance && <Appearance {...appearance} />}
        <div className="hidden sm:block">
          <ThemeToggle />
        </div>
      </div>
      <aside
        id="workspace-sections"
        className={clsx(
          "rail",
          folded && "is-folded",
          open ? "flex" : "hidden lg:flex",
        )}
        onKeyDown={(event) => {
          if (event.key === "Escape") setHint(undefined);
          if (
            open &&
            event.key === "Escape" &&
            !event.defaultPrevented &&
            !document.querySelector('[role="dialog"]')
          ) {
            closeSections();
          }
        }}
      >
        <div className="rail-brand hidden items-center justify-between gap-2 ps-5 pe-3 lg:flex">
          <Wordmark />
          <button
            type="button"
            aria-label={folded ? "Expand sidebar" : "Collapse sidebar"}
            title={folded ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => view.save({ ...view.value, folded: !folded })}
            className="tool-icon"
          >
            {folded ? (
              <PanelLeftOpen size={17} aria-hidden />
            ) : (
              <PanelLeftClose size={17} aria-hidden />
            )}
          </button>
        </div>
        <Link
          href="/settings/profile"
          onClick={() => setOpen(false)}
          className="org-link"
          title={workspace}
        >
          <Icon name="school" className="shrink-0" />
          <span className="min-w-0 flex-1 truncate">{workspace}</span>
          <Icon
            name="chevron-right"
            size={16}
            className="shrink-0 rtl:rotate-180"
          />
        </Link>
        <nav
          aria-label="Main"
          className="min-h-0 flex-1 overflow-y-auto px-3 pb-5"
          onScroll={() => {
            if (hint) setHint(undefined);
          }}
        >
          {[
            ...(pinned.length
              ? [{ id: "Pinned", title: "Pinned", links: pinned }]
              : []),
            ...groups,
          ].map((group) => {
            const items = group.links.filter(
              (item) => group.id === "Pinned" || !pins.includes(item.href),
            );
            if (!items.length) return null;
            const hidden = closed.includes(group.id) && (!folded || open);
            const currentGroup = items.some(
              (item) => item.href === active?.href,
            );
            const listId = "rail-list-" + group.id;
            return (
              <div className="rail-group" key={group.id}>
                {group.id !== "Workspace" && (
                  <button
                    type="button"
                    aria-controls={listId}
                    aria-expanded={!hidden}
                    data-active-group={currentGroup}
                    disabled={!view.ready}
                    onClick={() =>
                      view.save({
                        ...view.value,
                        closed: toggle(closed, group.id),
                      })
                    }
                    className="group-toggle"
                  >
                    <span>{group.title}</span>
                    <Icon name="chevron-down" size={14} />
                  </button>
                )}
                <ul id={listId} aria-label={group.title} hidden={hidden}>
                  {items.map((link) => (
                    <li key={link.href}>
                      <Link
                        prefetch={false}
                        onClick={() => setOpen(false)}
                        aria-current={
                          active?.href === link.href ? "page" : undefined
                        }
                        href={link.href}
                        title={folded && !open ? undefined : link.label}
                        onPointerEnter={(event) =>
                          showLabel(link, event.currentTarget)
                        }
                        onPointerLeave={() => setHint(undefined)}
                        onFocus={(event) =>
                          showLabel(link, event.currentTarget)
                        }
                        onBlur={() => setHint(undefined)}
                      >
                        <NavigationIcon name={link.icon} />
                        <span>{link.label}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </nav>
        {hint && folded && !open && (
          <span
            aria-hidden="true"
            className="rail-hint"
            style={{ top: hint.top }}
          >
            {hint.label}
          </span>
        )}
        {view.temporary && (
          <p className="px-4 text-xs">Navigation changes last until reload.</p>
        )}
        <div className="flex items-center justify-between bg-surface px-4 py-1 text-ink lg:hidden">
          {togglePin}
          <div className="sm:hidden">
            <ThemeToggle />
          </div>
        </div>
        {me && (
          <div className="rail-footer">
            <Link
              href="/settings/profile"
              onClick={() => setOpen(false)}
              title={me.name}
              className="flex min-w-0 flex-1 items-center gap-3"
            >
              <span aria-hidden className="avatar">
                {me.name?.slice(0, 2).toUpperCase() || "G"}
              </span>
              <span className="min-w-0">
                <strong className="block truncate text-sm font-semibold">
                  {me.name}
                </strong>
                <span className="block truncate text-xs capitalize text-ink-muted">
                  {org?.role ??
                    (me.kind === "user" ? "Account" : "Service account")}
                </span>
              </span>
            </Link>
            <Link
              href="/settings"
              onClick={() => setOpen(false)}
              aria-label="Workspace settings"
              title="Workspace settings"
              className="rounded-lg p-1.5 hover:bg-surface-muted"
            >
              <Icon name="settings" />
            </Link>
            <button
              type="button"
              onClick={() => {
                auth.signOut();
                window.location.replace("/signin");
              }}
              title="Sign out"
              aria-label="Sign out"
              className="rounded-lg p-2 hover:bg-surface-muted"
            >
              <Icon name="logout" />
            </button>
          </div>
        )}
      </aside>
      {open && (
        <button
          aria-label="Close sections"
          className="fixed inset-0 z-30 bg-black/35 lg:hidden"
          onClick={closeSections}
        />
      )}
    </>
  );
}
const navDefaults: { pins: string[]; closed: string[]; folded: boolean } = {
  folded: false,
  pins: [],
  closed: [],
};
function readNav(data: unknown) {
  if (!data || typeof data !== "object") return navDefaults;
  const list = (v: unknown): string[] =>
    Array.isArray(v)
      ? Array.from(new Set(v.filter((i) => typeof i === "string")))
      : [];
  return {
    folded: "folded" in data && data.folded === true,
    pins: list("pins" in data ? data.pins : null),
    closed: list("closed" in data ? data.closed : null).filter(
      (g) => g !== "Workspace",
    ),
  };
}
function toggle(list: string[], item: string) {
  return list.includes(item) ? list.filter((i) => i !== item) : [...list, item];
}
function Wordmark() {
  return (
    <Link
      href="/"
      className="flex items-center gap-2 text-lg font-bold tracking-tight lg:text-[20px]"
    >
      <Mark className="size-7 lg:size-8" />
      <span>GradeLLM</span>
    </Link>
  );
}
