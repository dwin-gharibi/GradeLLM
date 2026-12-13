import Image from "next/image";
import { Expand } from "lucide-react";

const pictures = {
  "rubric-weights":
    "Three weights for correctness, efficiency and documentation produce a score of 92 out of 100.",
  "judging-editor":
    "The code editor displays a Python solution beside the selected judge and scoring settings.",
  "graded-submission":
    "A completed run shows the score, confidence, release status and evidence for each criterion.",
  "roles-comparison":
    "The permission table compares access to submissions, grades and settings across workspace roles.",
  "push-destinations":
    "The integration catalog filtered to show push notifications.",
};

export function Screenshot({ name }: { name: keyof typeof pictures }) {
  return (
    <GuideFigure
      src={"/guides/" + name + ".jpg"}
      width={1440}
      height={name === "rubric-weights" ? 626 : 960}
      caption={pictures[name]}
      kind="screenshot"
    />
  );
}

export function GuideFigure({
  src,
  fullSize = src,
  still,
  width,
  height,
  caption,
  kind,
}: {
  src: string;
  fullSize?: string;
  still?: string;
  width: number;
  height: number;
  caption: string;
  kind: "screenshot" | "diagram";
}) {
  return (
    <figure className="my-6">
      <a
        className="block overflow-hidden rounded-lg border border-line"
        href={fullSize}
        target="_blank"
        rel="noopener noreferrer"
        aria-label={`Open full-size ${kind} in a new tab. ${caption}`}
      >
        <picture>
          {still && (
            <source media="(prefers-reduced-motion: reduce)" srcSet={still} />
          )}
          <Image
            src={src}
            unoptimized
            loading="lazy"
            width={width}
            height={height}
            alt={caption}
            className="block h-auto w-full cursor-zoom-in"
          />
        </picture>
      </a>
      <figcaption className="mt-2 flex gap-2 text-[13px] leading-relaxed text-ink-muted">
        <Expand aria-hidden size={15} className="mt-0.5 shrink-0" />
        {caption}
      </figcaption>
    </figure>
  );
}
