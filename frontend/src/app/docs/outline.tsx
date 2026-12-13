"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUp, Check, ChevronDown, Link2, ListTree } from "lucide-react";
import Link from "./guide-link";
import styles from "./docs.module.css";

export default function Outline() {
  const [topics, setTopics] = useState<{ id: string; title: string }[]>([]);
  const [active, setActive] = useState("");
  const [label, setLabel] = useState("Copy section link");
  const menu = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    const headings = Array.from(
      document.querySelectorAll("article[data-guide] h2[id]"),
    );
    setTopics(headings.map((h) => ({ id: h.id, title: h.textContent ?? "" })));
    const desktop = window.matchMedia("(min-width: 1320px)");
    const resize = () => {
      if (menu.current) menu.current.open = desktop.matches;
    };
    const track = () => {
      const end =
        window.innerHeight + window.scrollY >=
        document.documentElement.scrollHeight - 3;
      const heading = end
        ? headings.at(-1)
        : headings.filter((h) => h.getBoundingClientRect().top <= 135).at(-1);
      setActive(heading?.id ?? headings[0]?.id ?? "");
    };
    resize();
    track();
    desktop.addEventListener("change", resize);
    window.addEventListener("scroll", track, { passive: true });
    window.addEventListener("resize", track);
    return () => {
      desktop.removeEventListener("change", resize);
      window.removeEventListener("scroll", track);
      window.removeEventListener("resize", track);
    };
  }, []);

  useEffect(() => {
    setLabel("Copy section link");
  }, [active]);

  async function copy() {
    const url = new URL(window.location.href);
    url.hash = active;
    try {
      await navigator.clipboard.writeText(url.href);
      setLabel("Link copied");
    } catch {
      window.location.hash = active;
      setLabel("Copy from address bar");
    }
  }

  return (
    <details className={styles.outline} ref={menu}>
      <summary className="list-none">
        <ListTree size={16} aria-hidden />
        On this page
        <ChevronDown size={15} aria-hidden />
      </summary>
      <nav aria-label="On this page">
        {topics.map(({ id, title }, index) => (
          <Link
            key={id}
            href={"#" + id}
            aria-current={active === id ? "location" : undefined}
          >
            <span aria-hidden>{String(index + 1).padStart(2, "0")}</span>
            {title}
          </Link>
        ))}
      </nav>
      <div className={styles.outlineActions}>
        <button type="button" onClick={() => void copy()}>
          {label === "Link copied" ? (
            <Check size={15} aria-hidden />
          ) : (
            <Link2 size={15} aria-hidden />
          )}
          <span aria-live="polite">{label}</span>
        </button>
        <Link href="#main-content">
          <ArrowUp size={15} aria-hidden />
          Back to top
        </Link>
      </div>
    </details>
  );
}
