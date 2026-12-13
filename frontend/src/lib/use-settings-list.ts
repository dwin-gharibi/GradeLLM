"use client";

import useSWR from "swr";
import { fetcher, type Paginated } from "@/lib/api";

export function useSettingsList<T>(path: string | null) {
  return useSWR<Paginated<T>>(path && path + "#settings-list", async () => {
    const results: T[] = [];
    const separator = path!.includes("?") ? "&" : "?";
    for (let page = 1; ; page++) {
      const data = await fetcher<Paginated<T>>(
        path + separator + "page_size=200&page=" + page,
      );
      results.push(...data.results);
      if (!data.next || !data.results.length) {
        return {
          ...data,
          count: results.length,
          results,
          next: null,
          previous: null,
        };
      }
    }
  });
}
