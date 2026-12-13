"use client";

import { LoaderCircle, Mic, Square } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Button } from "@/components/panels/form";

const rate = 16_000;
const header = 44;
const maxSeconds = 120;

async function wav(chunks: Blob[], seconds: number) {
  const context = new OfflineAudioContext(1, 1, rate);
  const audio = await context.decodeAudioData(
    await new Blob(chunks).arrayBuffer(),
  );
  const frames = Math.min(audio.length, seconds * rate);
  if (!frames) throw new Error("Empty recording");
  const bytes = new DataView(new ArrayBuffer(header + frames * 2));
  function tag(offset: number, value: string) {
    for (let i = 0; i < value.length; i++)
      bytes.setUint8(offset + i, value.charCodeAt(i));
  }
  tag(0, "RIFF");
  bytes.setUint32(4, bytes.byteLength - 8, true);
  tag(8, "WAVEfmt ");
  bytes.setUint32(16, 16, true);
  bytes.setUint16(20, 1, true);
  bytes.setUint16(22, 1, true);
  bytes.setUint32(24, rate, true);
  bytes.setUint32(28, rate * 2, true);
  bytes.setUint16(32, 2, true);
  bytes.setUint16(34, 16, true);
  tag(36, "data");
  bytes.setUint32(40, frames * 2, true);
  const left = audio.getChannelData(0);
  const right = audio.numberOfChannels > 1 ? audio.getChannelData(1) : left;
  for (let i = 0; i < frames; i++) {
    const sample = Math.max(-1, Math.min(1, (left[i] + right[i]) / 2));
    bytes.setInt16(header + 2 * i, Math.round(sample * 32767), true);
  }
  return new File([bytes], `voice-${Date.now()}.wav`, { type: "audio/wav" });
}

type Take = {
  stream?: MediaStream;
  recorder?: MediaRecorder;
  timer?: number;
};

function release(take: Take) {
  window.clearInterval(take.timer);
  if (take.recorder?.state === "recording") take.recorder.stop();
  take.stream?.getTracks().forEach((track) => track.stop());
}

function clock(seconds: number) {
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

export function VoiceRecorder({
  disabled,
  bytesLeft,
  onBusy,
  onAttach,
}: {
  disabled: boolean;
  bytesLeft: number;
  onBusy: (busy: boolean) => void;
  onAttach: (file: File) => void;
}) {
  const [phase, setPhase] = useState<
    "ready" | "permission" | "recording" | "encoding"
  >("ready");
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState("");
  const active = useRef<Take | null>(null);
  const attach = useRef(onAttach);
  useEffect(() => {
    attach.current = onAttach;
  }, [onAttach]);
  const limit = Math.min(
    maxSeconds,
    Math.floor((bytesLeft - header) / (rate * 2)),
  );
  const cancel = useCallback(() => {
    const take = active.current;
    if (!take) return;
    active.current = null;
    release(take);
    setPhase("ready");
    onBusy(false);
  }, [onBusy]);

  useEffect(() => {
    window.addEventListener("pagehide", cancel);
    return () => {
      window.removeEventListener("pagehide", cancel);
      cancel();
    };
  }, [cancel]);

  async function start() {
    if (disabled || limit < 1 || active.current) return;
    if (
      !window.isSecureContext ||
      !navigator.mediaDevices?.getUserMedia ||
      !window.MediaRecorder ||
      !window.OfflineAudioContext
    ) {
      setError(
        "Use a supported browser on HTTPS or localhost, or attach a WAV or MP3 file.",
      );
      return;
    }
    const take: Take = {};
    active.current = take;
    setError("");
    setPhase("permission");
    onBusy(true);
    function fail(message: string) {
      if (active.current !== take) return;
      cancel();
      setError(message);
    }
    try {
      take.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (active.current !== take) return release(take);
      const recorder = new MediaRecorder(take.stream, {
        audioBitsPerSecond: 64000,
      });
      take.recorder = recorder;
      const chunks: Blob[] = [];
      let size = 0;
      recorder.ondataavailable = ({ data }) => {
        if (active.current !== take || !data.size) return;
        size += data.size;
        if (size > 8 * 1024 * 1024)
          return fail("Recording too large. Try a shorter answer.");
        chunks.push(data);
      };
      recorder.onerror = () =>
        fail(
          "Recording stopped unexpectedly. Check your microphone and try again.",
        );
      recorder.onstop = async () => {
        if (active.current !== take) return;
        release(take);
        setPhase("encoding");
        try {
          const file = await wav(chunks, limit);
          if (active.current !== take) return;
          if (file.size > bytesLeft)
            return fail("This recording exceeds the remaining upload space.");
          attach.current(file);
          cancel();
        } catch {
          fail(
            "Could not read this recording. Try again or attach a WAV or MP3 file.",
          );
        }
      };
      recorder.start(1000);
      const started = performance.now();
      setElapsed(0);
      setPhase("recording");
      take.timer = window.setInterval(() => {
        const seconds = Math.floor((performance.now() - started) / 1000);
        setElapsed(Math.min(seconds, limit));
        if (seconds >= limit) release(take);
      }, 250);
    } catch (error) {
      fail(
        error instanceof DOMException && error.name === "NotAllowedError"
          ? "Microphone access was denied. Allow it in your browser’s site settings or attach an audio file."
          : "Could not start recording. Check the microphone or attach a WAV or MP3 file.",
      );
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-xs leading-5">
      {phase === "ready" ? (
        <>
          <Button disabled={disabled || limit < 1} onClick={start}>
            <Mic aria-hidden size={16} /> Record voice
          </Button>
          <p className="min-w-0 flex-1 basis-52 text-ink-muted">
            {limit < 1
              ? "Remove a file to make room for a recording."
              : `Up to ${clock(limit)} · Stays on this device until you inspect or judge.`}
          </p>
        </>
      ) : (
        <>
          {phase === "recording" ? (
            <>
              <span className="inline-flex items-center gap-2 font-medium">
                <span className="size-2 rounded-full bg-bad motion-safe:animate-pulse" />
                Recording
                <span role="timer" className="tabular-nums">
                  {clock(elapsed)} / {clock(limit)}
                </span>
              </span>
              <Button
                tone="primary"
                onClick={() => active.current && release(active.current)}
              >
                <Square aria-hidden size={14} /> Stop and attach
              </Button>
            </>
          ) : (
            <span role="status" className="inline-flex items-center gap-2">
              <LoaderCircle
                size={14}
                aria-hidden
                className="motion-safe:animate-spin"
              />
              {phase === "permission"
                ? "Waiting for microphone access…"
                : "Preparing WAV…"}
            </span>
          )}
          <button
            type="button"
            onClick={cancel}
            className="min-h-9 font-medium text-accent hover:underline"
          >
            Cancel recording
          </button>
        </>
      )}
      {error && (
        <p className="w-full text-bad" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
