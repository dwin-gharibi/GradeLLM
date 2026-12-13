"use client";

import { SceneHeader } from "@/components/extension-header";
import Link from "next/link";
import { TransferLink } from "../exports/transfer-link";
import { useState } from "react";
import useSWR from "swr";

import { StandingsTable } from "@/components/panels/standings";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import {
  Button,
  FormErrors,
  SelectInput,
  TextInput,
  Toggle,
} from "@/components/panels/form";
import { Icon } from "@/components/icon";
import { useToast } from "@/components/ui/toast";
import { useAction } from "@/lib/use-action";
import {
  boards,
  fetcher,
  type BoardNaming,
  type BoardRanking,
  type BoardVisibility,
  type Me,
  type Paginated,
  type Scoreboard,
  type Standings,
} from "@/lib/api";

const VISIBILITY: { value: BoardVisibility; label: string; detail: string }[] =
  [
    {
      value: "private",
      label: "Workspace only",
      detail: "Only signed-in workspace members can view this board.",
    },
    {
      value: "link",
      label: "Anyone with the link",
      detail: "Anyone with the link can view the rankings without signing in.",
    },
    {
      value: "participants",
      label: "Entrants only",
      detail:
        "Each entrant gets a personal link to the board. Ask entrants to keep their links private.",
    },
  ];

const NAMING: { value: BoardNaming; label: string; detail: string }[] = [
  {
    value: "display_name",
    label: "By name",
    detail: "Publishes each entrant's name next to their score.",
  },
  {
    value: "handle",
    label: "By handle",
    detail:
      "Use each entrant’s chosen handle or a consistent pseudonym if they have no handle.",
  },
  {
    value: "anonymous",
    label: "Positions only",
    detail: "Show rankings without names or handles.",
  },
];

const RANKING: { value: BoardRanking; label: string }[] = [
  { value: "best_of", label: "Best attempt" },
  { value: "latest", label: "Latest attempt" },
  { value: "points", label: "Total points" },
  { value: "percentage", label: "Percentage" },
];

function Preview({ board }: { board: Scoreboard }) {
  const { data, error } = useSWR<Standings>(
    `/scoreboards/${board.id}/standings/`,
    fetcher,
    { refreshInterval: Math.max(5, board.refresh_seconds) * 1000 },
  );

  if (error) return <ErrorNote error={error} />;
  if (!data) return <Loading label="Reading the board" />;
  return <StandingsTable data={data} />;
}

export default function ScoreboardsPage() {
  const me = useSWR<Me>("/me/", fetcher);
  const permissions = me.data?.permissions ?? me.data?.scopes ?? [];
  const editable =
    permissions.includes("*") || permissions.includes("rubric.write");
  const toast = useToast();
  const action = useAction<unknown>();
  const [creating, setCreating] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [rotate, setRotate] = useState<Scoreboard | null>(null);
  const [visibility, setVisibility] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const empty = {
    slug: "",
    title: "",
    description: "",
    visibility: "private" as BoardVisibility,
    naming: "display_name" as BoardNaming,
    ranking: "best_of" as BoardRanking,
    is_active: true,
    limit: 100,
    refresh_seconds: 15,
  };
  const [form, setForm] = useState(empty);
  function open(board?: Scoreboard) {
    action.clearError();
    setEditing(board?.id ?? null);
    setForm(
      board
        ? {
            slug: board.slug,
            title: board.title,
            description: board.description,
            visibility: board.visibility,
            naming: board.naming,
            ranking: board.ranking,
            limit: board.limit,
            refresh_seconds: board.refresh_seconds,
            is_active: board.is_active,
          }
        : empty,
    );
    setCreating(true);
  }

  const list = useSWR<Paginated<Scoreboard>>(
    page === 1 ? "/scoreboards/" : "/scoreboards/?page=" + page,
    fetcher,
  );
  const rows = (list.data?.results ?? []).filter(
    (board) =>
      (!visibility || board.visibility === visibility) &&
      (board.title + " " + board.slug)
        .toLowerCase()
        .includes(search.toLowerCase().trim()),
  );

  const chosenVisibility = VISIBILITY.find((v) => v.value === form.visibility);
  const chosenNaming = NAMING.find((n) => n.value === form.naming);

  async function create() {
    const result = await action.run(
      () => (editing ? boards.update(editing, form) : boards.create(form)),
      {
        success: editing ? "Changes saved." : "Board created.",
        failure: "The board could not be saved.",
        revalidate: [(key: string) => key.startsWith("/scoreboards")],
      },
    );
    if (result) {
      setCreating(false);
      setVisibility("");
      setSearch("");
    }
  }

  async function copy(board: Scoreboard) {
    const url = `${window.location.origin}${board.share_url}`;
    try {
      await navigator.clipboard.writeText(url);
      toast.success("Link copied.", { body: url });
    } catch {
      toast.info("Copy this link", { body: url, duration: Infinity });
    }
  }

  return (
    <div className="space-y-6">
      <SceneHeader
        scene="results"
        className="flex flex-wrap items-start justify-between gap-3"
      >
        <div className="min-w-0 space-y-1 [overflow-wrap:anywhere]">
          <h1 className="text-2xl font-semibold">Scoreboards</h1>
          <p className="max-w-2xl text-sm text-ink-muted">
            Rankings update as grades are released. Held submissions and
            unresolved flags stay off the board.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <TransferLink dataset="scoreboards" />
          {editable && (
            <Button tone="primary" onClick={() => open()}>
              <Icon name="plus" size={16} /> New board
            </Button>
          )}
        </div>
      </SceneHeader>

      {!!list.data?.count && (
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative min-w-0 flex-1 basis-52">
            <Icon
              name="search"
              size={16}
              className="absolute start-3 top-2.5 text-ink-muted"
            />
            <TextInput
              type="search"
              aria-label="Search this page"
              placeholder="Search this page"
              className="ps-9"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div className="min-w-0">
            <SelectInput
              aria-label="Board visibility"
              value={visibility}
              onChange={(e) => setVisibility(e.target.value)}
            >
              <option value="">All audiences</option>
              {VISIBILITY.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.label}
                </option>
              ))}
            </SelectInput>
          </div>
        </div>
      )}
      {list.error ? <ErrorNote error={list.error} /> : null}
      {list.isLoading ? <Loading label="Loading boards" /> : null}
      {!list.isLoading && !rows.length ? (
        <Empty>
          {list.data?.count
            ? "No matching boards on this page."
            : "Create a board to track released grades."}
        </Empty>
      ) : null}

      <div className="space-y-3">
        {rows.map((board) => (
          <Card key={board.id}>
            <div className="flex flex-wrap items-start justify-between gap-3 pt-4">
              <div className="min-w-0 space-y-1 [overflow-wrap:anywhere]">
                <h2 className="flex items-center gap-2 font-semibold">
                  <Icon name="scoreboards" className="shrink-0 text-accent" />
                  {board.title}
                </h2>
                <p className="text-xs leading-relaxed text-ink-muted">
                  {board.slug} ·{" "}
                  {VISIBILITY.find((v) => v.value === board.visibility)?.label}
                  {" · "}
                  {NAMING.find((n) => n.value === board.naming)?.label}
                  {board.frozen_at ? " · frozen" : ""}
                  {!board.is_active && " · inactive"} ·{" "}
                  {RANKING.find((r) => r.value === board.ranking)?.label}
                </p>
                {board.description ? (
                  <p className="max-w-2xl text-sm text-ink-muted">
                    {board.description}
                  </p>
                ) : null}
              </div>
              <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
                <span className="me-2 text-sm tabular-nums text-ink-muted">
                  {board.entrants} entrants
                </span>
                {editable && (
                  <Button onClick={() => open(board)}>
                    <Icon name="edit" size={14} />
                    Edit
                  </Button>
                )}
                {board.share_url && board.visibility === "link" ? (
                  <>
                    <button
                      type="button"
                      onClick={() => copy(board)}
                      className="rounded border border-line-strong px-3 py-1 text-xs hover:border-accent/50"
                    >
                      Copy link
                    </button>
                    <Link
                      href={board.share_url}
                      target="_blank"
                      className="rounded border border-line-strong px-3 py-1 text-xs hover:border-accent/50"
                    >
                      Open
                    </Link>
                    {editable && (
                      <Button onClick={() => setRotate(board)}>New link</Button>
                    )}
                  </>
                ) : null}
                <button
                  type="button"
                  aria-expanded={expanded === board.id}
                  onClick={() =>
                    setExpanded(expanded === board.id ? null : board.id)
                  }
                  className="rounded border border-line-strong px-3 py-1 text-xs hover:border-accent/50"
                >
                  {expanded === board.id ? "Hide" : "Preview"}
                </button>
              </div>
            </div>
            {expanded === board.id ? (
              <div className="mt-4 border-t border-line-strong pt-4">
                <Preview board={board} />
              </div>
            ) : null}
          </Card>
        ))}
      </div>

      {(list.data?.previous || list.data?.next) && (
        <div className="flex items-center justify-end gap-2 text-sm">
          <Button
            disabled={!list.data.previous}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </Button>
          Page {page}
          <Button disabled={!list.data.next} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={!!rotate}
        onClose={() => setRotate(null)}
        title="Replace the public link?"
        description="Anyone using the old link will immediately lose access."
        tone="danger"
        confirmLabel="Replace link"
        busy={action.busy}
        onConfirm={async () => {
          if (
            rotate &&
            (await action.run(() => boards.rotate(rotate.id), {
              success: "New link issued.",
              failure: "The link could not be replaced.",
              revalidate: [(key: string) => key.startsWith("/scoreboards")],
            }))
          )
            setRotate(null);
        }}
      />
      <Dialog
        open={creating}
        onClose={() => setCreating(false)}
        dismissable={!action.busy}
        closeOnBackdrop={false}
        title={editing ? "Edit scoreboard" : "New scoreboard"}
        size="lg"
        footer={
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCreating(false)}
              disabled={action.busy}
              className="rounded border border-line-strong px-3 py-1.5 text-sm"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={
                action.busy ||
                !form.slug.trim() ||
                !form.title.trim() ||
                form.refresh_seconds < 5 ||
                form.limit < 1
              }
              onClick={create}
              className="rounded bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-40"
            >
              {action.busy ? "Saving…" : editing ? "Save changes" : "Create"}
            </button>
          </div>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2">
          {action.error != null && (
            <div className="sm:col-span-2">
              <FormErrors error={action.error} />
            </div>
          )}
          <label className="block space-y-1 text-sm">
            <span className="text-ink">Title</span>
            <input
              value={form.title}
              maxLength={255}
              onChange={(event) =>
                setForm({ ...form, title: event.target.value })
              }
              className="w-full rounded border border-line-strong bg-transparent p-2 text-sm"
            />
          </label>

          <label className="block space-y-1 text-sm">
            <span className="text-ink">Short name in the URL</span>
            <input
              value={form.slug}
              maxLength={64}
              disabled={!!editing}
              onChange={(event) =>
                setForm({
                  ...form,
                  slug: event.target.value
                    .toLowerCase()
                    .replace(/[^a-z0-9-]/g, "-"),
                })
              }
              placeholder="finals"
              className="w-full rounded border border-line-strong bg-transparent p-2 font-mono text-sm"
            />
          </label>

          <label className="block space-y-1 text-sm sm:col-span-2">
            <span className="text-ink">Description</span>
            <textarea
              value={form.description}
              onChange={(event) =>
                setForm({ ...form, description: event.target.value })
              }
              rows={2}
              className="w-full rounded border border-line-strong bg-transparent p-2 text-sm"
            />
          </label>

          <label className="block space-y-1 text-sm">
            <span className="text-ink">Who can see it</span>
            <select
              value={form.visibility}
              onChange={(event) =>
                setForm({
                  ...form,
                  visibility: event.target.value as BoardVisibility,
                })
              }
              className="w-full rounded border border-line-strong bg-transparent p-2 text-sm"
            >
              {VISIBILITY.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            <span className="block text-xs text-ink-faint">
              {chosenVisibility?.detail}
            </span>
          </label>

          <label className="block space-y-1 text-sm">
            <span className="text-ink">How entrants are shown</span>
            <select
              value={form.naming}
              onChange={(event) =>
                setForm({ ...form, naming: event.target.value as BoardNaming })
              }
              className="w-full rounded border border-line-strong bg-transparent p-2 text-sm"
            >
              {NAMING.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
            <span className="block text-xs text-ink-faint">
              {chosenNaming?.detail}
            </span>
          </label>

          <label className="block space-y-1 text-sm">
            <span className="text-ink">What counts</span>
            <select
              value={form.ranking}
              onChange={(event) =>
                setForm({
                  ...form,
                  ranking: event.target.value as BoardRanking,
                })
              }
              className="w-full rounded border border-line-strong bg-transparent p-2 text-sm"
            >
              {RANKING.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-sm">
            Refresh interval (seconds)
            <TextInput
              type="number"
              min={5}
              max={32767}
              value={form.refresh_seconds || ""}
              onChange={(e) =>
                setForm({ ...form, refresh_seconds: Number(e.target.value) })
              }
            />
          </label>
          <label className="space-y-1 text-sm">
            Maximum entrants
            <TextInput
              type="number"
              min={1}
              max={32767}
              value={form.limit || ""}
              onChange={(e) =>
                setForm({ ...form, limit: Number(e.target.value) })
              }
            />
          </label>
          <Toggle
            label="Active board"
            checked={form.is_active}
            onChange={(is_active) => setForm({ ...form, is_active })}
          />
        </div>
      </Dialog>
    </div>
  );
}
