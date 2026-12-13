import { useEffect, useRef } from "react";
import { ApiError, session } from "@/lib/api";
import { saveFile } from "./datasets";

export function supportsExport(scope: "run" | "assignment", format: string) {
  return scope === "run"
    ? format === "run" || format === "evidence"
    : format === "cohort" || format === "package";
}

function mime(value: string) {
  return value.split(";")[0].trim().toLowerCase();
}

export async function readExport(
  response: Response,
  expectedType: string,
  expectedSize?: number,
) {
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(
      body?.detail || `Export failed (${response.status})`,
      response.status,
      body,
    );
  }
  const type = mime(response.headers.get("content-type") ?? "");
  if (
    type !== mime(expectedType) &&
    !(
      expectedType === "application/zip" &&
      type === "application/x-zip-compressed"
    )
  )
    throw new Error(
      "The server returned an unexpected file type. Try the download again.",
    );
  const blob = await response.blob();
  if (expectedSize !== undefined && blob.size !== expectedSize)
    throw new Error(
      "The archive size changed. Refresh the list and try again.",
    );
  return blob;
}

export function useFileDownload(identity: string) {
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), [identity]);
  return async (
    filename: string,
    load: (init: RequestInit) => Promise<Blob>,
  ) => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const token = session.token();
    const tenant = session.tenant();
    const headers = new Headers();
    if (token) headers.set("Authorization", "Bearer " + token);
    if (tenant) headers.set("X-Tenant", tenant);
    const current = () =>
      !controller.signal.aborted &&
      token === session.token() &&
      tenant === session.tenant();
    try {
      const blob = await load({
        headers,
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
      });
      if (!current()) return false;
      saveFile(blob, filename);
      return true;
    } catch (error) {
      if (!current()) return false;
      throw error;
    } finally {
      if (active.current === controller) active.current = null;
    }
  };
}
