"use client";

import Image from "next/image";
import clsx from "clsx";
import { useState } from "react";

import brands from "@/lib/brands.json";
import connectorMarks from "@/lib/connector-marks.json";
import { ConnectorSymbol } from "./connector-symbol";

export function brandFor(name: string) {
  const key = name.replace(/^inspect_/, "").replaceAll("-", "_");
  const candidate = key.startsWith("mcp_")
    ? "mcp"
    : key.startsWith("claude_")
      ? "claude"
      : key.startsWith("langgraph_")
        ? "langgraph"
        : key.replace(/_(cheap|free)$/, "");
  return Object.hasOwn(brands, candidate)
    ? brands[candidate as keyof typeof brands]
    : null;
}

const symbols: Record<string, string> = {
  skill: "M12 2 2 7l10 5 10-5zM2 12l10 5 10-5M2 17l10 5 10-5",
  plugin: "M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5v4",
  mcp: "M3 12l8-8a4 4 0 0 1 6 6l-6 6M21 12l-8 8a4 4 0 0 1-6-6l6-6",
  OCR: "M3 8V3h5M16 3h5v5M21 16v5h-5M8 21H3v-5M7 9h10M12 9v8",
  STT: "M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4",
  TTS: "M2 9h5l6-5v16l-6-5H2zM17 9q3 3 0 6m3-9q5 6 0 12",
  Messaging:
    "M5 4h14a2 2 0 012 2v10a2 2 0 01-2 2h-8l-6 4v-4a2 2 0 01-2-2V6a2 2 0 012-2ZM7 9h10M7 13h6",
  Monitoring: "M3 13h4l3-8 5 14 3-8 3 2M3 21h18",
  Automation: "M14 2 4 14h7l-1 8 10-12h-7z",
  Alerts: "M5 17h14l-2-3V9a5 5 0 10-10 0v5ZM10 20q2 2 4 0M12 2v2",
  Source: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  Destination: "M3 11 21 3l-7 18-3-7zM11 14 21 3",
  table_quality: "M3 4h18v16H3zM3 9h18M3 14h18M10 9v11",
  JUDGE: "M12 3v17M6 20h12M4 7h16M6 7l-4 8h8zM18 7l-4 8h8z",
  JOB: "M12 2 3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10M8 4l9 5",
  TOOL: "M8 6 2 12l6 6M16 6l6 6-6 6M14 3l-4 18",
  LAB: "M8 3h8M10 3v7l-6 10h16l-6-10V3M8 15h8",
};

export function BrandIcon({
  name,
  category = "TOOL",
  size = 36,
}: {
  name: string;
  category?: string;
  size?: number;
}) {
  const [failed, setFailed] = useState("");
  const key = name.toLowerCase().replaceAll("-", "_");
  const mark = Object.hasOwn(connectorMarks, key)
    ? connectorMarks[key as keyof typeof connectorMarks]
    : null;
  const slug = mark || brandFor(name);
  const hasImage = slug && slug !== failed;
  const connector = ConnectorSymbol({ name: key });
  const symbol =
    symbols[name.replace(/^inspect_/, "")] ?? symbols[category] ?? symbols.TOOL;
  return (
    <span
      aria-hidden
      className={clsx(
        "brand-tile inline-grid shrink-0 place-items-center rounded-lg align-middle",
        hasImage
          ? "bg-white"
          : connector
            ? "bg-surface-muted text-ink-muted"
            : category === "Alerts"
              ? "bg-warn-soft text-warn"
              : category === "Monitoring" || category === "Source"
                ? "bg-ok-soft text-ok"
                : category === "Automation" || category === "LAB"
                  ? "bg-annotate-soft text-annotate"
                  : "bg-accent-soft text-accent",
      )}
      style={{ width: size, height: size }}
    >
      {hasImage ? (
        <Image
          unoptimized
          alt=""
          width={size}
          height={size}
          src={
            mark
              ? "/connectors/" + (mark.endsWith(".png") ? mark : mark + ".svg")
              : "/brand-icons/" + slug + ".svg"
          }
          loading="lazy"
          decoding="async"
          onError={() => setFailed(slug)}
          className={clsx("h-full w-full object-contain", mark && "p-[17%]")}
        />
      ) : (
        (connector ?? (
          <svg
            width="58%"
            height="58%"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d={symbol} />
          </svg>
        ))
      )}
    </span>
  );
}
