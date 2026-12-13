import Image from "next/image";
import { useCallback, useEffect, useState } from "react";
import {
  File,
  FileArchive,
  FileAudio,
  FileCode2,
  FileImage,
  FileSearch,
  FileSpreadsheet,
  FileText,
  FileVideo,
  LoaderCircle,
  Paperclip,
  X,
} from "lucide-react";
import clsx from "clsx";

import { Button, FormErrors } from "@/components/panels/form";
import { Notice } from "@/components/notice";
import type { Judgement, OcrLanguage } from "@/lib/api";
import { VoiceRecorder } from "./voice-recorder";

type Reading = NonNullable<Judgement["read"]>[number];

export const OCR_LANGUAGES: Record<OcrLanguage, string> = {
  eng: "English",
  fas: "Persian (فارسی)",
  ara: "Arabic (العربية)",
  "eng+fas": "English + Persian",
  "eng+ara": "English + Arabic",
};

export type Inspection = Reading & {
  excerpt: string;
  findings: { key: string; summary: string }[];
};

export function fileKind(file: File, reading?: Inspection) {
  const mime = reading?.mime_type || file.type;
  const ext = file.name.split(".").at(-1)?.toLowerCase() ?? "";
  if (mime.startsWith("image/") || /^(png|jpg|jpeg|webp|gif)$/.test(ext))
    return "image";
  if (mime.startsWith("audio/") || /^(mp3|wav)$/.test(ext)) return "audio";
  if (mime.startsWith("video/") || /^(webm|mp4)$/.test(ext)) return "video";
  if (
    /^(js|jsx|ts|tsx|py|java|sql|rb|go|rs|php|swift|c|h|cs|cpp|css|html|sh|r|ipynb)$/.test(
      ext,
    )
  )
    return "code";
  if (/^(csv|xls|xlsx|ods)$/.test(ext)) return "spreadsheet";
  if (/^(zip|gz|tar|rar)$/.test(ext)) return "archive";
  if (mime.startsWith("text/") || /^(docx?|md|txt|pdf|odt)$/.test(ext))
    return "document";
  return "file";
}

const icons = {
  image: FileImage,
  audio: FileAudio,
  video: FileVideo,
  code: FileCode2,
  spreadsheet: FileSpreadsheet,
  archive: FileArchive,
  document: FileText,
  file: File,
};

function size(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KiB";
  return (bytes / 1024 / 1024).toFixed(2) + " MiB";
}

function LocalPreview({ file, kind }: { file: File; kind: "image" | "audio" }) {
  const [preview, setPreview] = useState<{ file: File; url: string }>();
  useEffect(() => {
    let url: string | undefined;
    let active = true;
    async function load() {
      const bytes = new Uint8Array(await file.slice(0, 12).arrayBuffer());
      const signature = String.fromCharCode(...bytes);
      const raster =
        signature.startsWith("\x89PNG\r\n\x1a\n") ||
        signature.startsWith("\xff\xd8\xff") ||
        /^GIF8[79]a/.test(signature) ||
        (signature.startsWith("RIFF") && signature.endsWith("WEBP"));
      const audio =
        (signature.startsWith("RIFF") && signature.endsWith("WAVE")) ||
        signature.startsWith("ID3") ||
        (bytes[0] === 255 && (bytes[1] & 224) === 224);
      if (!active || (kind === "image" ? !raster : !audio)) return;
      url = URL.createObjectURL(file);
      setPreview({ file, url });
    }
    if (!file.type.includes("svg")) void load().catch(() => {});
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [file, kind]);
  if (preview?.file !== file) return null;
  return kind === "image" ? (
    <Image
      unoptimized
      width={128}
      height={96}
      src={preview.url}
      alt={`Preview of ${file.name}`}
      className="mt-2 h-24 w-32 rounded-md border border-line bg-surface-muted object-contain"
    />
  ) : (
    <audio
      className="mt-2 block h-10 w-full min-w-0"
      aria-label={`Play ${file.name}`}
      src={preview.url}
      controls
      preload="metadata"
    />
  );
}

function Notes({ file }: { file: Reading }) {
  const notes = [...(file.warnings ?? [])];
  if (file.error) notes.unshift(file.error);
  if (file.excerpt_truncated)
    notes.push("The excerpt shows part of the extracted text.");
  if (file.unavailable?.length)
    notes.push("Unavailable checks · " + file.unavailable.join(", "));
  if (!notes.length) return null;
  return (
    <ul className="mt-2 space-y-1 border-s-2 border-warn/50 ps-3 text-xs leading-5 text-warn">
      {[...new Set(notes)].map((note) => (
        <li key={note}>{note}</li>
      ))}
    </ul>
  );
}

function readingMethod(file: Reading) {
  const type = file.mime_type?.split("/")[0] || file.kind;
  if (file.media_mode === "ocr")
    return file.ocr_language
      ? "OCR text only · " + OCR_LANGUAGES[file.ocr_language]
      : "OCR text only";
  if (file.media_mode === "native")
    return type === "image" ? "Image pixels" : "Full recording";
  if (file.media_mode === "sampled")
    return type === "video" ? "Sampled video frames" : "Speech transcript";
  return file.media_mode;
}

function Description({ file }: { file: Reading }) {
  return (
    <p className="mt-0.5 text-xs leading-5 text-ink-muted">
      {[file.kind, file.language, readingMethod(file)]
        .filter(Boolean)
        .join(" · ")}
      {file.excerpt_bytes != null && " · " + size(file.excerpt_bytes) + " text"}
      {" · "}
      {file.included_facts != null
        ? `${file.included_facts} of ${file.facts} findings included`
        : `${file.facts} finding${file.facts === 1 ? "" : "s"}`}
    </p>
  );
}

export function FileReadings({ files }: { files: Judgement["read"] }) {
  if (!files?.length) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold">File evidence</h3>
      <ul
        aria-label="Inspected files"
        className="divide-y divide-line text-sm [overflow-wrap:anywhere]"
      >
        {files.map((file, index) => (
          <li key={index} className="py-2.5">
            <span className="font-medium">{file.path}</span>
            <Description file={file} />
            <Notes file={file} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function Preview({ file, first }: { file: Inspection; first: boolean }) {
  return (
    <div className="pt-1">
      <Description file={file} />
      <Notes file={file} />
      {file.excerpt?.trim() ? (
        <details open={first} className="mt-1">
          <summary className="text-[13px] font-medium text-accent">
            Extracted text
          </summary>
          <pre
            dir="auto"
            tabIndex={0}
            aria-label={`Extracted text from ${file.path}`}
            className="max-h-52 overflow-y-auto whitespace-pre-wrap rounded-lg bg-surface-muted p-3 font-mono text-xs leading-5 [overflow-wrap:anywhere]"
          >
            {file.excerpt}
          </pre>
          {(file.excerpt_bytes ?? 0) >
            new TextEncoder().encode(file.excerpt).length && (
            <p className="mt-1 text-xs text-ink-muted">
              Showing the first 4,000 characters.
            </p>
          )}
        </details>
      ) : file.mime_type?.startsWith("image/") &&
        file.media_mode !== "ocr" &&
        !file.error ? (
        <p className="mt-1 text-[13px] text-ink-muted">
          Image metadata checked. Choose Text only (OCR) and inspect again to
          preview the words.
        </p>
      ) : /^(audio|video)\//.test(file.mime_type ?? "") && !file.error ? (
        <p className="mt-1 text-[13px] text-ink-muted">
          Inspection identifies the file type. Choose how to assess it under
          Recording evidence.
        </p>
      ) : (
        !file.error && (
          <p className="mt-1 text-[13px] text-ink-muted">
            No readable text found. If the file contains writing, paste the
            relevant passage.
          </p>
        )
      )}
      {file.findings?.length > 0 && (
        <details>
          <summary className="text-[13px] font-medium text-accent">
            Inspection findings ({file.findings.length})
          </summary>
          <ul className="list-disc space-y-1 ps-5 pb-2 text-[13px] leading-5 text-ink-muted">
            {file.findings.map((fact, index) => (
              <li key={index}>{fact.summary}</li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

export function Attachments({
  files,
  change,
  onRecordingChange,
  busy,
  mayInspect,
  inspect,
  inspecting,
  inspected,
  error,
  invalid,
}: {
  files: File[];
  change: (files: File[]) => void;
  onRecordingChange: (busy: boolean) => void;
  busy: boolean;
  mayInspect: boolean;
  inspect: () => void;
  inspecting: boolean;
  inspected: Inspection[] | null;
  error: unknown;
  invalid: string;
}) {
  const [dragging, setDragging] = useState(false);
  const [recording, setRecording] = useState(false);
  const recordingChange = useCallback(
    (next: boolean) => {
      setRecording(next);
      onRecordingChange(next);
    },
    [onRecordingChange],
  );
  const locked = busy || inspecting || recording;
  const used = files.reduce((total, file) => total + file.size, 0);
  function add(incoming: FileList | null) {
    if (!locked && incoming?.length)
      change([...files, ...Array.from(incoming)]);
  }
  return (
    <section aria-label="Attachments" className="min-w-0 space-y-3">
      <label
        className={clsx(
          "flex min-w-0 flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-dashed px-4 py-3 focus-within:outline focus-within:outline-2 focus-within:outline-accent",
          dragging ? "border-accent bg-accent-soft" : "border-line-strong",
          locked
            ? "cursor-wait"
            : "cursor-pointer hover:border-accent hover:bg-surface-muted",
        )}
        onDragOver={(e) => {
          e.preventDefault();
          if (!locked) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          add(e.dataTransfer.files);
        }}
      >
        <span className="inline-flex items-center gap-2 text-[13px] font-semibold text-accent">
          <Paperclip size={17} aria-hidden />
          {dragging
            ? "Drop files here"
            : files.length
              ? "Add more files"
              : "Attach files"}
        </span>
        <span className="min-w-0 flex-1 basis-56 text-xs leading-5 text-ink-muted">
          Drop PDF, DOCX, code, images or recordings here.
          <span className="block">Up to 8 files · 8 MiB total</span>
        </span>
        <input
          type="file"
          multiple
          aria-label="Files"
          className="sr-only"
          disabled={locked}
          onChange={(e) => {
            add(e.currentTarget.files);
            e.currentTarget.value = "";
          }}
        />
      </label>
      <VoiceRecorder
        disabled={busy || inspecting || !!invalid}
        bytesLeft={files.length >= 8 ? 0 : 8 * 1024 * 1024 - used}
        onBusy={recordingChange}
        onAttach={(file) => change([...files, file])}
      />
      {!!files.length && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] font-medium" role="status">
              {files.length} {files.length === 1 ? "file" : "files"} ·{" "}
              {size(used)}
              {inspected && " · Inspected"}
            </span>
            {mayInspect && (
              <Button onClick={inspect} disabled={locked || Boolean(invalid)}>
                {inspecting ? (
                  <LoaderCircle
                    aria-hidden
                    size={16}
                    className="motion-safe:animate-spin"
                  />
                ) : (
                  <FileSearch size={16} aria-hidden />
                )}
                {inspecting
                  ? "Inspecting…"
                  : inspected
                    ? "Inspect again"
                    : "Inspect files"}
              </Button>
            )}
          </div>
          {mayInspect && (
            <p className="text-xs leading-5 text-ink-muted">
              Inspection uploads files to your workspace for a preview of the
              text and metadata. It does not contact a judge.
            </p>
          )}
          {invalid && <Notice tone="error">{invalid}</Notice>}
          <FormErrors error={error} title="Couldn’t inspect these files" />
          <ul aria-label="Selected uploads" className="divide-y divide-line">
            {files.map((file, i) => {
              const kind = fileKind(file, inspected?.[i]);
              const Icon = icons[kind];
              return (
                <li key={i} className="py-2">
                  <div className="flex items-center gap-2.5">
                    <Icon
                      aria-hidden
                      size={19}
                      className="shrink-0 text-accent"
                    />
                    <span className="min-w-0 flex-1 text-[13px] font-medium">
                      {file.name}
                    </span>
                    <span className="text-xs tabular-nums text-ink-muted">
                      {size(file.size)}
                    </span>
                    <button
                      type="button"
                      aria-label={"Remove " + file.name}
                      disabled={locked}
                      className="rounded-md p-2 hover:bg-surface-muted"
                      onClick={() =>
                        change(files.filter((_, index) => i !== index))
                      }
                    >
                      <X size={16} aria-hidden />
                    </button>
                  </div>
                  {!invalid && (kind === "image" || kind === "audio") && (
                    <LocalPreview file={file} kind={kind} />
                  )}
                  {inspected?.[i] && (
                    <Preview file={inspected[i]} first={i === 0} />
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
