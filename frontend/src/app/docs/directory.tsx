"use client";

import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { SceneExplorer } from "@/components/scene-explorer";
import Link from "./guide-link";
import { glyphs } from "./guide-icons";
import { categories, guides, guideUrl, type Guide } from "./guides";
import styles from "./docs.module.css";

export function GuideDirectory() {
  const [category, setCategory] = useState<Guide["group"]>("Start here");
  const pages = guides.filter(
    (guide) => guide.slug && guide.group === category,
  );
  return (
    <div className={styles.directory} id="start">
      <SceneExplorer
        title="Explore the guides"
        label="Guide categories"
        items={categories}
        current={category}
        onSelect={setCategory}
      />
      <div className={styles.paths}>
        {pages.map((guide) => {
          const Icon = glyphs[guide.slug];
          return (
            <Link key={guide.slug} href={guideUrl(guide)}>
              <Icon size={19} strokeWidth={1.7} aria-hidden />
              <span>
                {guide.title}
                <small>{guide.summary}</small>
              </span>
              <ChevronRight size={16} aria-hidden />
            </Link>
          );
        })}
      </div>
    </div>
  );
}
