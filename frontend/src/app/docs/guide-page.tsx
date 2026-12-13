import type { Metadata } from "next";
import type { ReactNode } from "react";
import Link from "./guide-link";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { GradeExample } from "@/components/grade-example";
import { Diagram } from "@/components/illustration";
import { guides, guideUrl } from "./guides";
import Outline from "./outline";
import { glyphs } from "./guide-icons";
import Reader from "./reader";
import styles from "./docs.module.css";

function getGuide(slug: string) {
  const guide = guides.find((g) => g.slug === slug);
  if (!guide) throw new Error("Unknown documentation topic " + slug);
  return guide;
}
export function guideMetadata(slug: string): Metadata {
  const guide = getGuide(slug);
  return { title: guide.nav + " · Documentation", description: guide.summary };
}

export function GuidePage({
  slug,
  children,
}: {
  slug: string;
  children: ReactNode;
}) {
  const guide = getGuide(slug);
  const index = guides.indexOf(guide);
  const Glyph = glyphs[guide.slug];
  const previous = guides[index - 1],
    next = guides[index + 1];
  return (
    <Reader key={guide.slug}>
      <header className={styles.intro}>
        <div>
          <span className={styles.breadcrumb}>
            <Glyph size={16} aria-hidden /> {guide.group}
            <span>
              Guide {index + 1} of {guides.length}
            </span>
          </span>
          <h1>{guide.title}</h1>
          <p>{guide.summary}</p>
          {!guide.slug && (
            <Link href="/docs/first-grade" className={styles.start}>
              Grade a solution <ChevronRight size={16} />
            </Link>
          )}
        </div>
        <div className={styles.drawing}>
          <Diagram inline scene={guide.scene} />
        </div>
      </header>
      <div className={guide.slug ? styles.chapter : undefined}>
        {guide.slug && <Outline />}
        <article className={styles.article} data-guide={guide.slug}>
          {children}
        </article>
      </div>
      {!guide.slug && (
        <div className="mt-9 max-w-2xl">
          <GradeExample />
        </div>
      )}
      <nav aria-label="Continue reading" className={styles.next}>
        {previous && (
          <Link href={guideUrl(previous)}>
            <span>
              <ChevronLeft size={15} />
              Previous
            </span>
            {previous.nav}
          </Link>
        )}
        {next && (
          <Link href={guideUrl(next)}>
            <span>
              Next
              <ChevronRight size={15} />
            </span>
            {next.nav}
          </Link>
        )}
      </nav>
    </Reader>
  );
}
