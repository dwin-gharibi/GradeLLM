"use client";

import { SelectInput } from "@/components/panels/form";
import { session, type Me } from "@/lib/api";

export function WorkspacePicker({ me }: { me: Me }) {
  const active = me.tenants.find((entry) => entry.slug === me.active_tenant);
  if (me.tenants.length <= 1) {
    return (
      <span className="text-sm font-medium text-ink">
        {active?.name || active?.slug || "No active workspace"}
        {active?.role && (
          <span className="ms-2 text-xs font-normal capitalize text-ink-muted">
            {active.role}
          </span>
        )}
      </span>
    );
  }
  return (
    <SelectInput
      aria-label="Active tenant"
      value={me.active_tenant ?? ""}
      onChange={(event) => {
        session.setTenant(event.target.value);
        window.location.reload();
      }}
      className="max-w-full"
    >
      {!active && (
        <option value="" disabled>
          Select a workspace
        </option>
      )}
      {me.tenants.map((entry) => (
        <option key={entry.slug} value={entry.slug}>
          {entry.name || entry.slug} · {entry.role}
        </option>
      ))}
    </SelectInput>
  );
}
