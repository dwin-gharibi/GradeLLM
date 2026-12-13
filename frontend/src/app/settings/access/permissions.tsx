import { useState } from "react";
import { Check, Minus, Search, ShieldCheck } from "lucide-react";

import { Button, SelectInput, TextInput } from "@/components/panels/form";
import { Card } from "@/components/primitives";
import type { RoleDescription } from "@/lib/api";
import styles from "./permissions.module.css";

const names: Record<string, string> = {
  "rubric.read": "View rubrics",
  "rubric.write": "Create and edit rubrics",
  "submission.write": "Submit work",
  "submission.read_own": "View own submissions",
  "submission.read": "View all submissions",
  "run.execute": "Start grading runs",
  "run.read_own": "View own results",
  "run.read": "View all grading results",
  "run.override": "Override scores and release grades",
  "analytics.read": "View workspace analytics",
  "integration.manage": "Manage integrations",
  "tenant.manage": "Manage workspace access",
  "*": "Full workspace access",
};

export function permissionName(id: string) {
  return Object.hasOwn(names, id) ? names[id] : id.replace(/[._]/g, " ");
}

export function permissionList(roles: RoleDescription[]) {
  const codes = new Set(roles.flatMap((role) => role.permissions));
  codes.delete("*");
  const ordered = Object.keys(names).filter((id) => codes.has(id));
  const additional = [...codes].filter((id) => !Object.hasOwn(names, id));
  return [...ordered, ...additional.sort()];
}

export function Permission({ id }: { id: string }) {
  return (
    <span className="block min-w-0 text-start">
      <span className="block text-[13px] font-medium leading-5 text-ink">
        {permissionName(id)}
      </span>
      <span className="block font-mono text-[11.5px] font-normal leading-[1.55] text-ink-muted">
        {id}
      </span>
    </span>
  );
}

export function RolePreview({ role }: { role: RoleDescription }) {
  return (
    <div aria-live="polite" className="border-t border-line pt-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <ShieldCheck size={17} aria-hidden className="text-accent" />
        {role.label} permissions
      </h3>
      {role.unrestricted ? (
        <p className="mt-2 text-[13px] leading-relaxed text-ink-muted">
          Everything in the workspace, including managing members and issuing
          unrestricted keys.
        </p>
      ) : (
        <ul className="mt-3 grid gap-x-4 gap-y-3 sm:grid-cols-2">
          {permissionList([role]).map((id) => (
            <li key={id}>
              <Permission id={id} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function grants(role: RoleDescription, id: string) {
  return role.unrestricted || role.permissions.includes(id);
}

export function RoleComparison({
  roles,
  rank,
}: {
  roles: RoleDescription[];
  rank: number;
}) {
  const [query, setQuery] = useState("");
  const [roleId, setRoleId] = useState("");
  const ordered = [...roles].sort((a, b) => b.rank - a.rank);
  const ownLevel = ordered.filter((role) => role.rank === rank);
  const selected = ordered.find((role) => role.value === roleId);
  const all = permissionList(roles);
  const term = query.toLowerCase().trim();
  const shown = all.filter(
    (id) =>
      (!selected || grants(selected, id)) &&
      `${permissionName(id)} ${id}`.toLowerCase().includes(term),
  );

  function level(role: RoleDescription) {
    return role.rank > rank
      ? "Above yours"
      : role.rank === rank
        ? "Your level"
        : "";
  }

  return (
    <Card
      title="What each role can do"
      subtitle="Compare the permissions each role receives by default. Access to all submissions or results includes your own."
    >
      <div className={styles.comparison}>
        <div className="mb-4 flex flex-wrap gap-2">
          <div className="relative min-w-0 flex-[2_1_16rem]">
            <Search
              size={16}
              aria-hidden
              className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-ink-muted"
            />
            <TextInput
              type="search"
              aria-label="Find a permission"
              className="ps-9"
              placeholder="Search by action or ID"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </div>
          <div className="min-w-0 flex-[1_1_14rem]">
            <SelectInput
              aria-label="Filter permissions by role"
              value={roleId}
              onChange={(event) => setRoleId(event.target.value)}
            >
              <option value="">All roles</option>
              {ordered.map((role) => (
                <option key={role.value} value={role.value}>
                  {role.label}
                  {level(role) && " · " + level(role)}
                </option>
              ))}
            </SelectInput>
          </div>
        </div>
        {ownLevel.length > 0 && (
          <p className={styles.compactRank}>
            Your access level matches{" "}
            {ownLevel.map((role) => role.label).join(" and ")}.
          </p>
        )}
        {(term || roleId) && (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <p role="status" className="text-[13px] text-ink-muted">
              {shown.length} of {all.length} permissions
              {selected && " · " + selected.label}
            </p>
            <Button
              tone="quiet"
              onClick={() => {
                setQuery("");
                setRoleId("");
              }}
            >
              Clear filters
            </Button>
          </div>
        )}
        {!shown.length ? (
          <p className="py-4 text-sm text-ink-muted">
            No permissions match. Try another action, ID or role.
          </p>
        ) : (
          <table className={styles.matrix} aria-label="Permissions by role">
            <thead>
              <tr>
                <th scope="col">Permission</th>
                {ordered.map((role) => (
                  <th
                    key={role.value}
                    scope="col"
                    data-selected={selected === role}
                  >
                    {role.label}
                    {level(role) && (
                      <span className="mt-1 block text-[11px] font-medium text-accent">
                        {level(role)}
                      </span>
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map((id) => (
                <tr key={id}>
                  <th scope="row">
                    <Permission id={id} />
                  </th>
                  {ordered.map((role) => {
                    const allowed = grants(role, id);
                    return (
                      <td
                        key={role.value}
                        data-selected={selected === role}
                        data-granted={allowed}
                      >
                        <span className="sr-only">
                          {allowed ? "Granted" : "Not granted"}
                        </span>
                        {allowed ? (
                          <Check
                            size={17}
                            strokeWidth={2.5}
                            aria-hidden
                            className="text-accent"
                          />
                        ) : (
                          <Minus
                            size={13}
                            aria-hidden
                            className="text-ink-faint"
                          />
                        )}
                        <span className={styles.compactLabel}>
                          {role.label}
                        </span>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
  );
}
