"use client";

import { ArrowUpRight, Plus, Search, SlidersHorizontal } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";

import { BrandIcon } from "@/components/brand-icon";
import {
  Button,
  Field,
  FormErrors,
  SelectInput,
  TextArea,
  TextInput,
  Toggle,
  fieldErrors,
} from "@/components/panels/form";
import { Card, ErrorNote, Loading } from "@/components/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { Menu } from "@/components/ui/menu";
import type { JudgeDescription } from "@/lib/api";
import {
  JUDGE_MODES,
  PROFILE_LIST,
  judgeProfiles,
  profileKeys,
  type JudgeProfile,
} from "@/lib/judge-profiles";
import { judgeSource } from "@/lib/judge-source";
import { useAction } from "@/lib/use-action";
import { useSettingsList } from "@/lib/use-settings-list";

function identifier(value: string) {
  return value
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .slice(0, 64)
    .replace(/^-+|-+$/g, "");
}

export function Profiles({
  judges,
  canEdit,
  canUse,
  catalogError,
}: {
  judges?: JudgeDescription[];
  canEdit: boolean;
  canUse: boolean;
  catalogError: unknown;
}) {
  const profiles = useSettingsList<JudgeProfile>(PROFILE_LIST);
  const [editing, edit] = useState<JudgeProfile | "new" | null>(null);
  const [deleting, remove] = useState<JudgeProfile | null>(null);
  const [query, search] = useState("");
  const [limit, show] = useState(6);
  const toggle = useAction<JudgeProfile>();
  const deletion = useAction<void>();
  useEffect(() => {
    if (
      canEdit &&
      new URLSearchParams(window.location.search).get("new") === "1"
    )
      edit("new");
  }, [canEdit]);

  function close() {
    edit(null);
    const url = new URL(window.location.href);
    if (url.searchParams.has("new")) {
      url.searchParams.delete("new");
      window.history.replaceState(window.history.state, "", url);
    }
  }

  const rows = profiles.data?.results ?? [];
  const filtered = rows.filter((item) =>
    [item.title, item.slug, item.base_judge, item.mode]
      .join(" ")
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  );

  return (
    <Card
      title="Judge profiles"
      subtitle="Save an installed judge, scoring mode and instructions for repeated use in Judge anything."
      action={
        canEdit && (
          <Button tone="primary" onClick={() => edit("new")}>
            <Plus size={16} aria-hidden /> Add judge
          </Button>
        )
      }
    >
      {profiles.error ? (
        <ErrorNote
          error={profiles.error}
          onRetry={() => void profiles.mutate()}
        />
      ) : !profiles.data ? (
        <Loading label="Loading judge profiles" />
      ) : !rows.length ? (
        <div className="flex items-start gap-3 text-[13px] leading-relaxed text-ink-muted">
          <SlidersHorizontal
            size={17}
            className="mt-0.5 shrink-0"
            aria-hidden
          />
          <p>
            {canEdit
              ? "Try a profile for lab reports that asks for a citation with each finding. You can change its instructions without changing the installed model."
              : "No profiles yet. A rubric editor can add a profile for this workspace."}
          </p>
        </div>
      ) : (
        <>
          {(rows.length > 6 || query) && (
            <div className="relative mb-3">
              <Search
                size={16}
                aria-hidden
                className="absolute start-3 top-3 text-ink-muted"
              />
              <TextInput
                type="search"
                aria-label="Find a judge profile"
                placeholder="Search profiles by name, judge or mode"
                className="ps-9"
                value={query}
                onChange={(e) => {
                  search(e.target.value);
                  show(6);
                }}
              />
            </div>
          )}
          {!filtered.length && (
            <p role="status" className="text-sm text-ink-muted">
              No profiles match this search.
            </p>
          )}
          <ul className="divide-y divide-line" aria-label="Judge profiles">
            {filtered.slice(0, limit).map((row) => {
              const base = judges?.find(
                (judge) => judge.name === row.base_judge,
              );
              const state = !row.is_active
                ? "Inactive"
                : base?.available
                  ? "Active"
                  : !judges && !catalogError
                    ? "Checking availability"
                    : "Unavailable";
              return (
                <li
                  key={row.id}
                  className="flex min-w-0 flex-wrap items-start gap-3 py-3 first:pt-0 last:pb-0"
                >
                  <BrandIcon name={row.base_judge} category="JUDGE" size={34} />
                  <div className="min-w-0 flex-1 basis-48 [overflow-wrap:anywhere]">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <h3 className="text-sm font-semibold">{row.title}</h3>
                      <span
                        className={
                          state === "Active"
                            ? "text-xs text-ok"
                            : "text-xs text-ink-muted"
                        }
                      >
                        {state}
                      </span>
                    </div>
                    <p className="mt-1 text-xs text-ink-muted">
                      {row.base_judge} ·{" "}
                      {judgeSource(row.base_judge, base?.provider)} · {row.mode}
                      {base?.costs_money ? " · Metered" : ""} ·{" "}
                      <code>{row.slug}</code>
                    </p>
                    <details className="mt-1 text-[13px] text-ink-muted">
                      <summary className="cursor-pointer py-1 font-medium">
                        Instructions
                      </summary>
                      <p className="disclosure-body whitespace-pre-wrap leading-relaxed">
                        {row.instructions}
                      </p>
                    </details>
                  </div>
                  <div className="flex flex-wrap items-center gap-3">
                    {canUse && row.is_active && base?.available && (
                      <Link
                        href={"/judge?profile=" + encodeURIComponent(row.id)}
                        aria-label={"Use " + row.title + " in Judge anything"}
                        className="inline-flex min-h-9 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
                      >
                        Use profile <ArrowUpRight size={15} aria-hidden />
                      </Link>
                    )}
                    {canEdit && (
                      <Menu
                        label={"Actions for " + row.title}
                        items={[
                          {
                            id: "edit",
                            label: "Edit profile",
                            run: () => edit(row),
                          },
                          {
                            id: "active",
                            label: row.is_active ? "Deactivate" : "Activate",
                            disabled:
                              toggle.busy ||
                              (!row.is_active && !base?.available),
                            disabledReason:
                              !row.is_active && !base?.available
                                ? "Choose an available base judge first."
                                : undefined,
                            run: () =>
                              void toggle.run(
                                () =>
                                  judgeProfiles.change(row.id, {
                                    is_active: !row.is_active,
                                  }),
                                {
                                  success: row.is_active
                                    ? "Profile deactivated."
                                    : "Profile activated.",
                                  failure: "Could not update the profile",
                                  revalidate: profileKeys,
                                },
                              ),
                          },
                          {
                            id: "delete",
                            label: "Delete profile…",
                            tone: "danger",
                            run: () => {
                              deletion.clearError();
                              remove(row);
                            },
                          },
                        ]}
                      />
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
          {filtered.length > limit && (
            <Button className="mt-3" onClick={() => show(limit + 12)}>
              Show more profiles
            </Button>
          )}
        </>
      )}
      {canEdit && editing && (
        <ProfileEditor
          initial={editing === "new" ? null : editing}
          judges={judges}
          catalogError={catalogError}
          close={close}
          saved={(profile) => {
            search("");
            show(
              Math.max(
                limit,
                rows.findIndex((row) => row.id === profile.id) + 1,
                rows.length + 1,
              ),
            );
            close();
          }}
        />
      )}
      {canEdit && deleting && (
        <ConfirmDialog
          open
          title={"Delete " + deleting.title + "?"}
          description="This removes the saved instructions from the workspace. Deactivate the profile instead if you might reuse it."
          confirmLabel="Delete profile"
          tone="danger"
          busy={deletion.busy}
          onClose={() => remove(null)}
          onConfirm={async () => {
            await deletion.run(() => judgeProfiles.remove(deleting.id), {
              success: "Judge profile deleted.",
              failure: "Could not delete the judge profile",
              revalidate: profileKeys,
              onDone: () => remove(null),
            });
          }}
        >
          <FormErrors error={deletion.error} />
        </ConfirmDialog>
      )}
    </Card>
  );
}

function ProfileEditor({
  initial,
  judges,
  catalogError,
  close,
  saved,
}: {
  initial: JudgeProfile | null;
  judges?: JudgeDescription[];
  catalogError: unknown;
  close: () => void;
  saved: (profile: JudgeProfile) => void;
}) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [manualSlug, setSlug] = useState(initial?.slug);
  const slug = manualSlug ?? identifier(title);
  const [base, setBase] = useState(initial?.base_judge ?? "");
  const [instructions, setInstructions] = useState(initial?.instructions ?? "");
  const [mode, setMode] = useState<JudgeProfile["mode"]>(
    initial?.mode ?? "balanced",
  );
  const [active, setActive] = useState(initial?.is_active ?? true);
  const save = useAction<JudgeProfile>();
  const selected = judges?.find((judge) => judge.name === base);
  const valid =
    title.trim() &&
    /^[a-zA-Z0-9_-]{1,64}$/.test(slug) &&
    instructions.trim() &&
    selected &&
    (!active || selected.available);

  function submit() {
    if (!valid || save.busy) return;
    const draft = {
      title: title.trim(),
      instructions: instructions.trim(),
      mode,
      base_judge: base,
      is_active: active,
    };
    void save.run(
      () =>
        initial
          ? judgeProfiles.change(initial.id, draft)
          : judgeProfiles.create({ ...draft, slug }),
      {
        success: initial ? "Judge profile updated." : "Judge profile created.",
        failure: "Could not save the judge profile",
        revalidate: profileKeys,
        onDone: saved,
      },
    );
  }

  return (
    <Dialog
      open
      size="lg"
      onClose={close}
      closeOnBackdrop={false}
      dismissable={!save.busy}
      title={initial ? "Edit judge profile" : "Add judge profile"}
      description="This profile uses an installed judge. Your workspace administrator manages provider credentials."
      footer={
        <>
          <Button disabled={save.busy} onClick={close}>
            Cancel
          </Button>
          <Button
            tone="primary"
            disabled={!valid || save.busy}
            onClick={submit}
          >
            {save.busy
              ? "Saving…"
              : initial
                ? "Save changes"
                : "Create profile"}
          </Button>
        </>
      }
    >
      <fieldset
        disabled={save.busy}
        className="min-w-0 space-y-4 [overflow-wrap:anywhere]"
      >
        <FormErrors error={save.error} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Profile name" errors={fieldErrors(save.error, "title")}>
            {(props) => (
              <TextInput
                {...props}
                value={title}
                maxLength={128}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Lab report feedback"
              />
            )}
          </Field>
          <Field
            label="Identifier"
            errors={fieldErrors(save.error, "slug")}
            hint={
              initial
                ? "Fixed when the profile was created."
                : "Use letters A–Z, digits, hyphens or underscores. Permanent once saved."
            }
          >
            {(props) => (
              <TextInput
                {...props}
                value={slug}
                maxLength={64}
                disabled={!!initial}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="lab-report"
              />
            )}
          </Field>
          <Field
            label="Base judge"
            errors={fieldErrors(save.error, "base_judge")}
          >
            {(props) => (
              <SelectInput
                {...props}
                value={base}
                onChange={(e) => setBase(e.target.value)}
              >
                <option disabled value="">
                  {judges ? "Choose an installed judge" : "Loading judges…"}
                </option>
                {base && !selected && (
                  <option value={base} disabled>
                    {base} · unavailable
                  </option>
                )}
                {judges
                  ?.slice()
                  .sort((a, b) => Number(b.available) - Number(a.available))
                  .map((judge) => (
                    <option key={judge.name} value={judge.name}>
                      {judge.name} · {judgeSource(judge.name, judge.provider)}
                      {judge.available
                        ? judge.costs_money
                          ? " · metered"
                          : ""
                        : " · unavailable"}
                    </option>
                  ))}
              </SelectInput>
            )}
          </Field>
          <Field label="Scoring mode" errors={fieldErrors(save.error, "mode")}>
            {(props) => (
              <SelectInput
                {...props}
                value={mode}
                onChange={(e) =>
                  setMode(e.target.value as JudgeProfile["mode"])
                }
              >
                {JUDGE_MODES.map((item) => (
                  <option key={item.name} value={item.name}>
                    {item.label}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
        </div>
        {catalogError ? (
          <ErrorNote error={catalogError} />
        ) : (
          base &&
          judges && (
            <p
              role="status"
              className="text-[13px] leading-relaxed text-ink-muted"
            >
              {!selected ? (
                "This judge is no longer installed. Choose another judge."
              ) : !selected.available ? (
                <>
                  {selected.reason && (
                    <span className="block">{selected.reason}</span>
                  )}
                  Choose another judge or save the profile as inactive.
                </>
              ) : base === "heuristic" ? (
                "The offline heuristic measures signals in the answer. It cannot interpret custom instructions."
              ) : (
                [
                  selected.model,
                  selected.native_media ? "Multimedia" : "Text only",
                  selected.costs_money
                    ? "Metered"
                    : "Provider charges may apply",
                ].join(" · ")
              )}
            </p>
          )
        )}
        <Field
          label="Instructions"
          errors={fieldErrors(save.error, "instructions")}
          hint="Shared with your workspace. Each request adds its criterion and any extra guidance."
        >
          {(props) => (
            <TextArea
              {...props}
              value={instructions}
              rows={5}
              maxLength={4096}
              placeholder="Cite the table or figure supporting each claim. Identify one conclusion that needs more evidence."
              onChange={(e) => setInstructions(e.target.value)}
            />
          )}
        </Field>
        <Toggle
          label="Active"
          checked={active}
          onChange={setActive}
          hint="Make this profile available in Judge anything."
        />
      </fieldset>
    </Dialog>
  );
}
