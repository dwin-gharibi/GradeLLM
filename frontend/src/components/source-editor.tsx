"use client";

import dynamic from "next/dynamic";
import { useState, useEffect, useRef } from "react";
import {
  CodeXml,
  Copy,
  FileText,
  Maximize2,
  Minimize2,
  Redo2,
  Search,
  Undo2,
  WrapText,
  type LucideIcon,
} from "lucide-react";
import { useToast } from "@/components/ui/toast";
import styles from "./source-editor.module.css";
import type { EditorCommands } from "./source-view";

const View = dynamic(() => import("./source-view"), {
  ssr: false,
  loading: () => (
    <div className={styles.loading} role="status">
      Opening editor…
    </div>
  ),
});

const syntax = {
  python: "Python",
  javascript: "JavaScript",
  typescript: "TypeScript",
  java: "Java",
  cpp: "C / C++",
  go: "Go",
  rust: "Rust",
  html: "HTML",
  sql: "SQL",
  json: "JSON",
  markdown: "Markdown",
};
export type Syntax = keyof typeof syntax;
const extension: Record<string, Syntax> = {
  py: "python",
  js: "javascript",
  mjs: "javascript",
  jsx: "javascript",
  ts: "typescript",
  tsx: "typescript",
  java: "java",
  c: "cpp",
  cpp: "cpp",
  h: "cpp",
  hpp: "cpp",
  go: "go",
  rs: "rust",
  html: "html",
  htm: "html",
  sql: "sql",
  json: "json",
  md: "markdown",
};

export default function SourceEditor({
  value,
  onChange,
  label,
  disabled = false,
  filename,
  startInCode = false,
}: {
  value: string;
  onChange: (text: string) => void;
  label: string;
  disabled?: boolean;
  filename?: string;
  startInCode?: boolean;
}) {
  const toast = useToast();
  const commands = useRef<EditorCommands | null>(null);
  const editor = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({
    line: 1,
    column: 1,
    undo: false,
    redo: false,
  });
  const [manual, setManual] = useState<Syntax | "text" | null>(null);
  const [language, setLanguage] = useState<Syntax>("python");
  const ext = filename?.split(".").pop()?.toLowerCase() ?? "";
  const selected =
    manual ??
    (Object.hasOwn(extension, ext)
      ? extension[ext]
      : startInCode
        ? "python"
        : "text");
  const code = selected !== "text";
  const [wrap, setWrap] = useState(true);
  const [fullscreen, setFullscreen] = useState<boolean | null>(null);
  useEffect(() => {
    const sync = () =>
      setFullscreen(
        document.fullscreenEnabled
          ? document.fullscreenElement === editor.current
          : null,
      );
    sync();
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  const tools: Array<{
    label: string;
    icon: LucideIcon;
    run: () => void;
    disabled?: boolean;
    active?: boolean;
  }> = [
    {
      label: "Undo",
      icon: Undo2,
      run: () => commands.current?.undo(),
      disabled: !position.undo || disabled,
    },
    {
      label: "Redo",
      icon: Redo2,
      run: () => commands.current?.redo(),
      disabled: !position.redo || disabled,
    },
    {
      label: "Find in editor",
      icon: Search,
      run: () => commands.current?.find(),
    },
    {
      label: "Wrap lines",
      icon: WrapText,
      run: () => setWrap((w) => !w),
      active: wrap,
    },
    {
      label: "Copy to clipboard",
      icon: Copy,
      disabled: !value,
      run: async () => {
        try {
          await navigator.clipboard.writeText(value);
          toast.success("Copied to clipboard.");
        } catch (error) {
          toast.error(
            "Could not copy. Select the text and use your keyboard shortcut.",
            error,
          );
        }
      },
    },
    ...(fullscreen === null
      ? []
      : [
          {
            label: fullscreen ? "Exit full screen" : "Full screen",
            icon: fullscreen ? Minimize2 : Maximize2,
            run: async () => {
              try {
                if (fullscreen) await document.exitFullscreen();
                else await editor.current?.requestFullscreen();
                commands.current?.focus();
              } catch (error) {
                toast.error("Full screen is unavailable.", error);
              }
            },
          },
        ]),
  ];
  return (
    <div className={styles.editor} data-source-editor ref={editor}>
      <div className={styles.toolbar}>
        <div className={styles.modes} role="group" aria-label="Editor mode">
          <button
            type="button"
            aria-pressed={code}
            onClick={() => {
              if (!code) setManual(language);
            }}
          >
            <CodeXml size={16} aria-hidden /> Code
          </button>
          <button
            type="button"
            aria-pressed={!code}
            onClick={() => {
              if (code) setLanguage(selected);
              setManual("text");
            }}
          >
            <FileText size={15} aria-hidden /> Text
          </button>
        </div>
        {code && (
          <select
            aria-label="Editor language"
            className={styles.language}
            value={selected}
            onChange={(e) => {
              const lang = e.target.value as Syntax;
              setManual(lang);
              setLanguage(lang);
            }}
          >
            {Object.entries(syntax).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        )}
        <div className={styles.tools} role="group" aria-label="Editing tools">
          {tools.map(({ icon: Glyph, label, run, disabled, active }) => (
            <button
              key={label}
              type="button"
              aria-label={label}
              title={label}
              aria-pressed={active}
              disabled={disabled}
              onClick={run}
            >
              <Glyph size={16} strokeWidth={1.75} aria-hidden />
            </button>
          ))}
        </div>
      </div>
      <View
        value={value}
        onChange={onChange}
        label={label}
        language={selected}
        wrap={wrap}
        disabled={disabled}
        commands={commands}
        report={setPosition}
        onLanguageError={(lang) =>
          toast.error(
            "Could not load " +
              syntax[lang] +
              " highlighting. You can keep editing.",
          )
        }
      />
      <div className={styles.status}>
        <span>
          {code
            ? "Ln " + position.line + ", Col " + position.column
            : (value.trim() ? value.trim().split(/\s+/).length : 0) + " words"}
        </span>
        <span>
          {value.length.toLocaleString()}{" "}
          {value.length === 1 ? "character" : "characters"}
        </span>
        {code && (
          <span title="Press Escape, then Tab to move focus out of the editor.">
            Esc then Tab to leave
          </span>
        )}
      </div>
    </div>
  );
}
