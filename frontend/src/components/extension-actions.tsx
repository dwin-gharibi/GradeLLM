"use client";
import { useState } from "react";
import { Icon } from "@/components/icon";
import dynamic from "next/dynamic";
import useSWR from "swr";
import { FormErrors, Button } from "@/components/panels/form";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Loading } from "@/components/primitives";
import {
  fetcher,
  request,
  type InspectorDescription,
  type Me,
} from "@/lib/api";
import { useAction } from "@/lib/use-action";
const Editor = dynamic(() => import("./extension-editor"), {
  loading: () => <Loading />,
});
import {
  route,
  path,
  refresh,
  type Definition,
  type Kind,
  type Template,
} from "@/lib/extensions";
type Operation =
  | { kind: Kind; existing?: Definition; template?: Template }
  | { remove: Definition };

export function useExtensionManager(
  inspectors: InspectorDescription[] = [],
  me?: Me,
  workspace = false,
) {
  const permitted =
    workspace ||
    (me?.permissions ?? me?.scopes ?? []).some(
      (p) => p === "*" || p === "tenant.manage",
    );
  const items = useSWR<Definition[]>(permitted ? route : null, fetcher);
  const [operation, setOperation] = useState<Operation | null>(null);
  const action = useAction<unknown>();
  function close() {
    setOperation(null);
    action.clearError();
  }
  function create(kind: Kind, template?: Template) {
    setOperation({ kind, template });
  }
  function actions(tool: string) {
    if (!permitted) return null;
    const item = items.data?.find((ext) => ext.tool === tool);
    const spec = inspectors.find(
      (i) => i.tool === tool && !i.name.startsWith("custom_"),
    );
    if (!item && !spec) return null;
    const source = item ?? spec!;
    return (
      <div className="flex flex-wrap items-center gap-2">
        {item && (
          <Button
            onClick={() => setOperation({ kind: item.kind, existing: item })}
          >
            <Icon name="edit" size={15} /> Edit
          </Button>
        )}
        {item?.kind !== "mcp" && (
          <Button
            onClick={() =>
              setOperation({
                kind: item?.kind ?? "plugin",
                template: {
                  title: ("Copy of " + source.title).slice(0, 96),
                  description: source.description,
                  sample: source.sample,
                  instructions: item?.instructions ?? "",
                  terms: item?.terms ?? [],
                  avoid_terms: item?.avoid_terms ?? [],
                  match_mode: item?.match_mode ?? "substring",
                  case_sensitive: item?.case_sensitive ?? false,
                  checks: item?.checks ?? [source.name],
                },
              })
            }
          >
            <Icon name="copy" size={15} />{" "}
            {item ? "Duplicate" : "Customize a copy"}
          </Button>
        )}
        {item && (
          <button
            type="button"
            className="inline-flex items-center gap-1 rounded-md p-2 text-xs font-medium text-bad hover:bg-bad-soft"
            onClick={() => setOperation({ remove: item })}
          >
            <Icon name="trash" size={15} /> Delete
          </button>
        )}
      </div>
    );
  }
  const remove = operation && "remove" in operation ? operation.remove : null;
  const dialog = permitted && operation && (
    <>
      {"kind" in operation && (
        <Editor
          {...operation}
          inspectors={inspectors.filter((i) => !i.name.startsWith("custom_"))}
          skills={items.data?.filter((item) => item.kind === "skill") ?? []}
          onClose={close}
        />
      )}
      {remove && (
        <ConfirmDialog
          open
          title={"Delete " + remove.title + "?"}
          onClose={() => close()}
          confirmLabel="Delete extension"
          tone="danger"
          busy={action.busy}
          description="Remove this tool from any reviewer profiles and inspection plugins that use it before deleting."
          consequence="This permanently deletes the definition and any stored token."
          onConfirm={async () => {
            await action.run(
              () => request(path(remove), { method: "DELETE" }),
              {
                success: "Extension deleted.",
                failure: "Could not delete the extension",
                revalidate: refresh,
                onDone: () => close(),
              },
            );
          }}
        >
          <FormErrors error={action.error} />
        </ConfirmDialog>
      )}
    </>
  );
  return { items, dialog, actions, create };
}
