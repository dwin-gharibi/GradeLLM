"use client";
import {
  useEffect,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent,
  type MouseEvent,
} from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Sketch, type Scene } from "./grading-scene";
import styles from "./scenes.module.css";

function partRegion(button: HTMLElement): Element {
  const target = button.dataset.target;
  return (
    (target &&
      button
        .closest(".grading-board")
        ?.querySelector(`[data-part="${CSS.escape(target)}"]`)) ||
    button
  );
}

export function partAt(event: MouseEvent<HTMLElement>) {
  const region = partRegion(event.currentTarget);
  if (!event.detail && event.type === "click") {
    return region.querySelector<SVGElement>("[data-inspecting]");
  }
  for (const node of document.elementsFromPoint(event.clientX, event.clientY)) {
    const part = node.closest<SVGElement>("[data-piece-id]");
    if (part && region.contains(part)) return part;
  }
  return null;
}

export function usePartHover(onInspect?: (part: string) => void) {
  const last = useRef<SVGElement | null>(null);
  function highlight(part: SVGElement | null) {
    if (last.current === part) return;
    last.current?.removeAttribute("data-inspecting");
    last.current = part;
    part?.setAttribute("data-inspecting", "");
    onInspect?.(part?.dataset.pieceId ?? "");
  }
  function visibleParts(button: HTMLElement) {
    const region = partRegion(button);
    return Array.from(
      region.querySelectorAll<SVGElement>("[data-piece-id]"),
    ).filter((part) => part.getClientRects().length > 0);
  }
  return {
    onFocus: (event: FocusEvent<HTMLElement>) => {
      if (onInspect && event.currentTarget.matches(":focus-visible")) {
        highlight(visibleParts(event.currentTarget)[0] ?? null);
      }
    },
    onKeyDown: (event: KeyboardEvent<HTMLElement>) => {
      if (
        !onInspect ||
        event.altKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.metaKey
      )
        return;
      if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key))
        return;
      const parts = visibleParts(event.currentTarget);
      if (!parts.length) return;
      event.preventDefault();
      const index = last.current ? parts.indexOf(last.current) : -1;
      const target =
        event.key === "Home"
          ? 0
          : event.key === "End"
            ? parts.length - 1
            : event.key === "ArrowRight"
              ? index + 1
              : Math.max(index, 0) - 1;
      highlight(parts[(target + parts.length) % parts.length]);
    },
    onPointerMove: (event: MouseEvent<HTMLElement>) => highlight(partAt(event)),
    onPointerLeave: () => highlight(null),
    onBlur: () => highlight(null),
  };
}

export function PieceExplorer({
  scene,
  book,
  start,
  onNext,
}: {
  scene: Scene;
  book?: boolean;
  start?: string;
  onNext: () => void;
}) {
  const region = useRef<HTMLDivElement>(null);
  const [parts, setParts] = useState<string[]>([]);
  const [value, setValue] = useState(start ?? "");
  const [hover, setHover] = useState("");
  const current = hover || value;
  useEffect(() => {
    const nodes =
      region.current?.querySelectorAll<SVGElement>("[data-piece-id]") ?? [];
    setParts(Array.from(nodes, (n) => n.dataset.pieceId!).filter(Boolean));
  }, []);
  useEffect(() => {
    const nodes =
      region.current?.querySelectorAll<SVGElement>("[data-piece-id]") ?? [];
    for (const part of nodes)
      part.toggleAttribute("data-inspecting", part.dataset.pieceId === current);
  }, [current]);
  function step(delta: number) {
    if (!parts.length) return;
    const i = value ? parts.indexOf(value) : delta > 0 ? -1 : 0;
    setHover("");
    setValue(parts[(i + delta + parts.length) % parts.length]);
  }
  return (
    <div className={styles.preview + " relative my-4 rounded-lg"}>
      <div
        className={
          styles.sheet + " mx-auto h-[clamp(11rem,33dvh,21rem)] w-[84%] py-3"
        }
        ref={region}
        onPointerMove={(e) => setHover(partAt(e)?.dataset.pieceId ?? "")}
        onPointerLeave={() => setHover("")}
        onClick={(e) => {
          const name = partAt(e)?.dataset.pieceId;
          setValue(name ?? "");
          setHover("");
        }}
      >
        <Sketch scene={scene} book={book} />
      </div>
      <button
        className="absolute end-2 top-[40%] grid size-9 -translate-y-1/2 place-items-center rounded-full border border-line bg-surface text-ink-muted hover:border-accent hover:text-accent sm:end-4"
        type="button"
        aria-label={
          scene === "score"
            ? "Show next illustration, sample score 92%"
            : "Show next illustration"
        }
        onClick={onNext}
      >
        <ChevronRight size={17} aria-hidden />
      </button>
      {parts.length > 0 && (
        <div className="relative flex items-center justify-center gap-1 border-t border-line px-2 py-1.5">
          <button
            type="button"
            className="tool-icon"
            aria-label="Previous part"
            onClick={() => step(-1)}
          >
            <ChevronLeft aria-hidden size={16} />
          </button>
          <select
            aria-label="Inspect an illustration part"
            className="min-h-9 min-w-0 max-w-[70%] bg-surface-sunken px-2 text-center text-[13px] font-medium"
            value={current}
            onChange={(e) => {
              setHover("");
              setValue(e.target.value);
            }}
          >
            <option value="">Explore parts</option>
            {parts.map((part) => (
              <option key={part} value={part}>
                {part}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="tool-icon"
            aria-label="Next part"
            onClick={() => step(1)}
          >
            <ChevronRight aria-hidden size={16} />
          </button>
        </div>
      )}
    </div>
  );
}
