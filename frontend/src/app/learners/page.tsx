"use client";

import Link from "next/link";
import { TransferLink } from "../exports/transfer-link";
import dynamic from "next/dynamic";
import { useState } from "react";
import useSWR from "swr";
import {
  ArrowUpRight,
  FileStack,
  Fingerprint,
  LayoutGrid,
  List,
  Mail,
  Pencil,
  UserRound,
  UserRoundPlus,
  X,
} from "lucide-react";

import styles from "./directory.module.css";

import {
  filterStyle,
  Initials,
  Pager,
  SearchBox,
  useCohortAccess,
  useSearchTerm,
} from "@/components/cohort-controls";
import { SceneHeader } from "@/components/extension-header";
import { useWorkspaceView } from "@/components/workspace-view";
import { Button } from "@/components/panels/form";
import { Card, Empty, ErrorNote, Loading } from "@/components/primitives";
import { fetcher, type Paginated } from "@/lib/api";
import type { LearnerRow } from "@/lib/panels";

const LearnerEditor = dynamic(
  () =>
    import("@/components/panels/learner-editor").then(
      (mod) => mod.LearnerEditor,
    ),
  { loading: () => <Loading label="Opening learner details" /> },
);

const parseLayout = (value: unknown) => (value === "grid" ? "grid" : "list");

function ExternalIds({ learner }: { learner: LearnerRow }) {
  const entries = Object.entries(learner.external_ids ?? {});
  if (!entries.length)
    return <span className={styles.missing}>None linked</span>;
  return (
    <dl className={styles.sources}>
      {entries.map(([source, id]) => (
        <div key={source}>
          <dt title={source}>
            <bdi>{source.replaceAll("_", " ")}</bdi>
          </dt>
          <dd>
            <bdi>{id}</bdi>
          </dd>
        </div>
      ))}
    </dl>
  );
}

function LearnerActions({
  learner,
  onEdit,
}: {
  learner: LearnerRow;
  onEdit?: () => void;
}) {
  return (
    <div className={styles.actions}>
      <Link
        href={`/learners/${learner.id}`}
        aria-label={`Portfolio for ${learner.display_name}`}
        className={styles.portfolio}
      >
        Portfolio <ArrowUpRight size={15} aria-hidden />
      </Link>
      <Link
        href={`/submissions?learner=${learner.id}`}
        aria-label={`Submissions for ${learner.display_name}`}
        title="Submissions"
      >
        <FileStack size={16} aria-hidden />
        <span className={styles.actionLabel}>Submissions</span>
      </Link>
      {onEdit && (
        <button
          type="button"
          aria-label={`Edit ${learner.display_name}`}
          title="Edit learner"
          onClick={onEdit}
        >
          <Pencil size={15} aria-hidden />
        </button>
      )}
    </div>
  );
}

export default function LearnersPage() {
  const { can, me } = useCohortAccess();
  const canEdit = can("submission.write") && can("submission.read");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [ordering, setOrdering] = useState("display_name");
  const layout = useWorkspaceView<string>(me, "learners", "list", parseLayout);
  const grid = layout.value === "grid";
  const [editor, setEditor] = useState<LearnerRow | "new" | null>(null);
  const term = useSearchTerm(query);
  const params = new URLSearchParams({
    ordering: ordering + ",id",
    page: String(page),
  });
  if (term) params.set("search", term);
  const { data, error, isLoading, mutate } = useSWR<Paginated<LearnerRow>>(
    `/learners/?${params}`,
    fetcher,
  );

  const showIds = data?.results.some(
    (learner) => Object.keys(learner.external_ids ?? {}).length > 0,
  );
  const showEmail = data?.results.some((learner) => learner.email);

  function actions(learner: LearnerRow) {
    return (
      <LearnerActions
        learner={learner}
        onEdit={
          canEdit
            ? () => {
                setEditor(learner);
                window.scrollTo({ top: 0 });
              }
            : undefined
        }
      />
    );
  }

  function name(learner: LearnerRow) {
    return (
      <Link href={`/learners/${learner.id}`} className={styles.name}>
        <bdi>{learner.display_name}</bdi>
      </Link>
    );
  }

  function email(learner: LearnerRow) {
    return learner.email ? (
      <bdi>{learner.email}</bdi>
    ) : (
      <span className={styles.missing}>No email on file</span>
    );
  }

  return (
    <div className="space-y-5">
      <SceneHeader
        scene="people"
        className="flex flex-wrap items-start justify-between gap-4"
      >
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            Learners{" "}
            {data && (
              <span className={styles.count}>
                {data.count.toLocaleString()}
              </span>
            )}
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            Open a portfolio to see progress by assignment and skill.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <TransferLink dataset="learners" />
          {canEdit && (
            <Button
              tone={editor === "new" ? "quiet" : "primary"}
              onClick={() => setEditor(editor === "new" ? null : "new")}
            >
              {editor === "new" ? (
                <X size={16} aria-hidden />
              ) : (
                <UserRoundPlus size={16} aria-hidden />
              )}
              {editor === "new" ? "Close" : "New learner"}
            </Button>
          )}
        </div>
      </SceneHeader>

      {canEdit && editor && (
        <LearnerEditor
          key={editor === "new" ? "new" : editor.id}
          learner={editor === "new" ? null : editor}
          onChanged={(saved) => {
            setEditor(null);
            if (saved === null && data?.results.length === 1 && page > 1) {
              setPage(page - 1);
            } else {
              mutate();
            }
          }}
          onCancel={() => setEditor(null)}
        />
      )}

      <div className={styles.toolbar}>
        <SearchBox
          label="Search learners"
          hint="Search by name or email"
          value={query}
          onChange={(value) => {
            setQuery(value);
            setPage(1);
          }}
        />
        <select
          aria-label="Sort learners"
          className={filterStyle}
          value={ordering}
          onChange={(event) => {
            setOrdering(event.target.value);
            setPage(1);
          }}
        >
          <option value="display_name">Name A–Z</option>
          <option value="-display_name">Name Z–A</option>
          <option value="email">Email A–Z</option>
        </select>
        <div
          className="flex rounded-lg border border-line bg-surface p-0.5"
          role="group"
          aria-label="Layout"
        >
          {["list", "grid"].map((mode) => (
            <button
              key={mode}
              type="button"
              onClick={() => layout.save(mode)}
              aria-label={mode === "grid" ? "Grid view" : "List view"}
              aria-pressed={grid === (mode === "grid")}
              className="rounded-md px-3 py-2 text-ink-muted aria-pressed:bg-accent-soft aria-pressed:text-accent"
            >
              {mode === "grid" ? (
                <LayoutGrid size={17} aria-hidden />
              ) : (
                <List size={17} aria-hidden />
              )}
            </button>
          ))}
        </div>
      </div>
      {error ? (
        <ErrorNote error={error} />
      ) : isLoading || !data ? (
        <Loading label="Loading learners" />
      ) : data.results.length === 0 ? (
        <Card>
          <Empty>
            {term
              ? "No learners match. Try part of a name or email address."
              : "No learners yet."}
          </Empty>
          {term && (
            <Button
              tone="quiet"
              onClick={() => {
                setPage(1);
                setQuery("");
              }}
            >
              Clear search
            </Button>
          )}
        </Card>
      ) : (
        <>
          <div className={styles.directory}>
            {grid ? (
              <ul className={styles.cards} aria-label="Learner directory">
                {data.results.map((learner) => (
                  <li key={learner.id} className={styles.card}>
                    <div className={styles.identity}>
                      <Initials name={learner.display_name} />
                      <div>
                        {name(learner)}
                        <div className={styles.email}>{email(learner)}</div>
                      </div>
                    </div>
                    {showIds && (
                      <div className={styles.idBlock}>
                        <span className={styles.mobileLabel}>External IDs</span>
                        <ExternalIds learner={learner} />
                      </div>
                    )}
                    {actions(learner)}
                  </li>
                ))}
              </ul>
            ) : (
              <div className={styles.frame}>
                <table aria-label="Learner directory" className={styles.roster}>
                  <thead>
                    <tr>
                      <th
                        scope="col"
                        aria-sort={
                          ordering === "display_name"
                            ? "ascending"
                            : ordering === "-display_name"
                              ? "descending"
                              : undefined
                        }
                      >
                        <span>
                          <UserRound size={14} aria-hidden />
                          Learner
                        </span>
                      </th>
                      {showEmail && (
                        <th
                          scope="col"
                          aria-sort={
                            ordering === "email" ? "ascending" : undefined
                          }
                        >
                          <span>
                            <Mail size={14} aria-hidden />
                            Email
                          </span>
                        </th>
                      )}
                      {showIds && (
                        <th scope="col">
                          <span>
                            <Fingerprint size={14} aria-hidden />
                            External IDs
                          </span>
                        </th>
                      )}
                      <th scope="col" className={styles.end}>
                        Actions
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.results.map((learner) => (
                      <tr key={learner.id}>
                        <td>{name(learner)}</td>
                        {showEmail && (
                          <td className={styles.email}>{email(learner)}</td>
                        )}
                        {showIds && (
                          <td className={styles.idBlock}>
                            <span className={styles.mobileLabel} aria-hidden>
                              External IDs
                            </span>
                            <ExternalIds learner={learner} />
                          </td>
                        )}
                        <td className={styles.end}>{actions(learner)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          <Pager
            data={data}
            page={page}
            onChange={setPage}
            label="Learner pages"
          />
        </>
      )}
    </div>
  );
}
