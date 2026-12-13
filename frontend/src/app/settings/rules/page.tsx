"use client";

import { SceneHeader } from "@/components/extension-header";
import { useState } from "react";
import Link from "next/link";
import clsx from "clsx";

import { RuleSetEditor, useRuleSets } from "@/components/panels/rule-editor";
import { Button, TextInput } from "@/components/panels/form";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Capabilities, type Me } from "@/lib/api";
import useSWR from "swr";
import type { RuleSetRow } from "@/lib/panels";

export default function RuleSettingsPage() {
  const { data, error, isLoading, mutate } = useRuleSets();
  const capabilities = useSWR<Capabilities>("/capabilities/", fetcher);
  const [selected, setSelected] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [search, setSearch] = useState("");
  const { data: me } = useSWR<Me>("/me/", fetcher);
  const writable = (me?.permissions ?? me?.scopes ?? []).some(
    (p) => p === "*" || p === "rubric.write",
  );

  if (error) return <ErrorNote error={error} />;
  if (isLoading || !data) return <Loading />;

  const active: RuleSetRow | null =
    data.results.find((row) => row.id === selected) ?? data.results[0] ?? null;

  const filtered = data.results.filter((row) =>
    [row.title, row.description, row.slug, row.source]
      .join(" ")
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  return (
    <div className="space-y-6 [overflow-wrap:anywhere]">
      <SceneHeader
        scene="review"
        className="flex flex-wrap items-start justify-between gap-4"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Rule sets</h1>
          <p className="mt-1 text-sm text-ink-muted">
            <Link href="/settings" className="text-accent hover:underline">
              Settings
            </Link>{" "}
            · Choose which requirements to check before judges review a
            submission.
          </p>
        </div>
        {writable && (
          <Button
            tone={creating ? "quiet" : "primary"}
            onClick={() => setCreating((value) => !value)}
          >
            {creating ? "Close" : "New rule set"}
          </Button>
        )}
      </SceneHeader>

      {creating && (
        <RuleSetEditor
          ruleSet={null}
          onChanged={(next) => {
            setCreating(false);
            mutate();
            if (next) setSelected(next.id);
          }}
        />
      )}

      {data.results.length === 0 && !creating ? (
        <Card>
          <Empty>This workspace has no rule sets.</Empty>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[240px_minmax(0,1fr)]">
          <div className="space-y-4">
            <Card
              title={`${data.count} rule set${data.count === 1 ? "" : "s"}`}
            >
              <TextInput
                type="search"
                aria-label="Search rules"
                placeholder="Find a rule or fact"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
              {!filtered.length && (
                <p className="mt-2 text-[13px] text-ink-muted">
                  No matching rules.
                </p>
              )}
              <ul className="mt-2 max-h-[52vh] space-y-1 overflow-auto p-1">
                {filtered.map((ruleSet) => (
                  <li key={ruleSet.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelected(ruleSet.id);
                        setCreating(false);
                      }}
                      aria-current={
                        ruleSet.id === active?.id ? "true" : undefined
                      }
                      className={clsx(
                        "w-full rounded-md px-2.5 py-2 text-start text-sm",
                        ruleSet.id === active?.id
                          ? "bg-accent-soft text-accent"
                          : "text-ink-muted hover:bg-surface-muted",
                      )}
                    >
                      <span className="block">{ruleSet.title}</span>
                      <span className="font-mono text-[11px] text-ink-faint">
                        {ruleSet.slug}@{ruleSet.version} · {ruleSet.rule_count}{" "}
                        rules
                        {!ruleSet.is_active && " · inactive"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </Card>

            {capabilities.data && (
              <Card
                title="Operators"
                subtitle="Check the syntax and facts you can use in a rule"
              >
                <ul className="flex flex-wrap gap-1.5">
                  {capabilities.data.rule_operators.map((operator) => (
                    <li
                      key={operator}
                      className="rounded-md bg-surface-sunken px-1.5 py-0.5 font-mono text-[10px] text-ink-muted"
                    >
                      {operator}
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </div>

          {active && !creating && (
            <div className="space-y-4">
              <RuleSetEditor
                key={active.id}
                ruleSet={active}
                readOnly={!writable}
                onChanged={(next) => {
                  mutate();
                  setSelected(next?.id ?? null);
                }}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
