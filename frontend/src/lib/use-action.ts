"use client";

import { useCallback, useState } from "react";
import { mutate } from "swr";

import { useToast } from "@/components/ui/toast";

export interface ActionOptions<T> {
  success: string;
  failure: string;
  revalidate?: (string | ((key: string) => boolean))[];
  undo?: { label: string; run: (result: T) => void | Promise<void> };
  onDone?: (result: T) => void;
  onError?: (error: unknown) => void;
}

export function useAction<T>() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const run = useCallback(
    async (
      perform: () => Promise<T>,
      options: ActionOptions<T>,
    ): Promise<T | null> => {
      if (busy) return null;
      setBusy(true);
      setError(null);
      try {
        const result = await perform();

        for (const key of options.revalidate ?? []) {
          if (typeof key === "function") {
            await mutate(
              (cacheKey) => typeof cacheKey === "string" && key(cacheKey),
            );
          } else {
            await mutate(key);
          }
        }

        toast.success(options.success, {
          undo: options.undo
            ? {
                label: options.undo.label,
                run: () => options.undo!.run(result),
              }
            : undefined,
        });
        options.onDone?.(result);
        return result;
      } catch (caught) {
        setError(caught);
        toast.error(options.failure, caught);
        options.onError?.(caught);
        return null;
      } finally {
        setBusy(false);
      }
    },
    [busy, toast],
  );

  return { run, busy, error, clearError: () => setError(null) };
}
