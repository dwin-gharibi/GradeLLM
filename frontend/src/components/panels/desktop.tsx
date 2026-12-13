import { useState } from "react";
import useSWR from "swr";
import { fetcher, request } from "@/lib/api";
import { Card, ErrorNote, Loading } from "@/components/primitives";

type Session = {
  state: "disabled" | "idle" | "busy" | "starting" | "ready" | "failed";
  session?: string;
  paths?: string[];
  jpeg?: string;
  frame?: number;
  remaining?: number;
};

const button =
  "rounded-md border border-line bg-surface px-3 py-2 text-[13px] font-medium hover:bg-surface-muted disabled:opacity-50";
export function SandboxDesktop({ runId }: { runId: string }) {
  const url = `/runs/${runId}/desktop/`;
  const [path, choose] = useState("");
  const [typing, type] = useState("");
  const [key, press] = useState("Return");
  const [pending, wait] = useState(false);
  const [problem, report] = useState<unknown>(null);
  const { data, error, mutate } = useSWR<Session>(url, fetcher, {
    refreshInterval: (session) =>
      session?.state === "ready"
        ? 1000
        : session && ["starting", "busy", "failed"].includes(session.state)
          ? 2500
          : 0,
    dedupingInterval: 500,
  });
  async function send(command: Record<string, unknown>) {
    wait(true);
    report(null);
    try {
      await request(url, {
        method: "POST",
        headers: data?.session ? { "X-Desktop-Session": data.session } : {},
        body: JSON.stringify(command),
      });
      if (command.action === "type") type("");
      await mutate();
    } catch (err) {
      report(err);
    } finally {
      wait(false);
    }
  }
  if (error) return <ErrorNote error={error} />;
  if (!data) return <Loading />;
  const file = data.paths?.includes(path) ? path : (data.paths?.[0] ?? "");
  const mode = file.toLowerCase().endsWith(".py") ? "desktop" : "browser";
  return (
    <Card
      title="Interactive sandbox"
      subtitle="Open a disposable copy in a private, offline session. Manual checks do not change the grade."
    >
      {problem ? <ErrorNote error={problem} /> : null}
      {data.state === "disabled" && (
        <p className="text-sm text-ink-muted">
          This deployment has no interactive worker enabled.
        </p>
      )}
      {data.state === "busy" && (
        <p role="status" className="text-sm">
          Another reviewer is using this sandbox.
        </p>
      )}
      {data.state === "failed" && (
        <p role="alert" className="text-sm text-bad">
          The sandbox could not start or capture the display. Check the worker
          image and entry file.
        </p>
      )}
      {data.state === "idle" &&
        (file ? (
          <div className="flex flex-wrap items-end gap-3">
            <label className="block min-w-0 flex-1 basis-52 text-sm">
              Entry file
              <select
                className="mt-1 block w-full rounded-md border border-line bg-surface p-2"
                value={file}
                onChange={(e) => choose(e.target.value)}
              >
                {data.paths?.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="rounded-md bg-accent px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
              disabled={pending}
              onClick={() => send({ action: "start", path: file, mode })}
            >
              Start {mode === "browser" ? "browser" : "desktop"}
            </button>
          </div>
        ) : (
          <p className="text-sm text-ink-muted">
            This submission has no HTML or Python entry file.
          </p>
        ))}
      {(data.state === "starting" || data.state === "ready") && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            {data.state === "starting" ? (
              <p role="status" className="text-sm">
                Waiting for the desktop worker…
              </p>
            ) : (
              <span className="text-sm tabular-nums text-ink-muted">
                1024 × 768 · Frame {data.frame} · Up to {data.remaining}s left
              </span>
            )}
            <button
              type="button"
              disabled={pending}
              className={button}
              onClick={() => send({ action: "stop" })}
            >
              End session
            </button>
          </div>
          {data.jpeg && (
            <>
              <p className="text-xs text-ink-muted">
                Click the display to interact, or send Tab and Return below. Use
                sample data only.
              </p>
              <button
                type="button"
                className="block w-full max-w-[1024px] cursor-crosshair overflow-hidden rounded-lg border border-line"
                disabled={pending}
                aria-label="Sandbox display, press Enter to send Return"
                onClick={(event) => {
                  if (!event.detail) {
                    void send({ action: "key", key: "Return" });
                    return;
                  }
                  const rect = event.currentTarget.getBoundingClientRect();
                  void send({
                    action: "click",
                    x: Math.min(
                      1023,
                      Math.floor(
                        ((event.clientX - rect.left) * 1024) / rect.width,
                      ),
                    ),
                    y: Math.min(
                      767,
                      Math.floor(
                        ((event.clientY - rect.top) * 768) / rect.height,
                      ),
                    ),
                  });
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  alt="Current sandbox desktop"
                  className="w-full"
                  width={1024}
                  height={768}
                  src={`data:image/jpeg;base64,${data.jpeg}`}
                />
              </button>
              <form
                className="flex flex-wrap items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (typing) void send({ action: "type", text: typing });
                }}
              >
                <input
                  aria-label="Text to type"
                  autoComplete="off"
                  maxLength={200}
                  className="min-w-0 flex-1 rounded-md border border-line bg-surface px-3 py-2 text-sm"
                  placeholder="Type into the selected field"
                  value={typing}
                  onChange={(e) => type(e.target.value)}
                />
                <button
                  type="submit"
                  className={button}
                  disabled={!typing || pending}
                >
                  Send text
                </button>
                <select
                  aria-label="Keyboard key"
                  className={button}
                  value={key}
                  onChange={(e) => press(e.target.value)}
                >
                  {[
                    "Return",
                    "Tab",
                    "Escape",
                    "BackSpace",
                    "Left",
                    "Right",
                    "Up",
                    "Down",
                    "space",
                    "Home",
                    "End",
                  ].map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
                <button
                  type="button"
                  className={button}
                  disabled={pending}
                  onClick={() => send({ action: "key", key })}
                >
                  Send key
                </button>
              </form>
            </>
          )}
        </div>
      )}
    </Card>
  );
}
