"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "./guide-link";
import { usePathname } from "next/navigation";
import { searchGuides } from "./search";
import { ChevronDown, Menu, X, Search, Hash } from "lucide-react";
import { glyphs } from "./guide-icons";
import { Mark } from "@/components/primitives";
import { ThemeToggle } from "@/components/theme";
import { GitHubLink } from "@/components/github-link";
import { useAuthOptions } from "@/lib/auth-options";
import { session } from "@/lib/api";
import { SITE_ONLY } from "@/lib/site-mode";
import { categories, guides, guideUrl } from "./guides";
import styles from "./docs.module.css";

function WorkspaceLink() {
  const { data: access } = useAuthOptions();
  const [signed, setSigned] = useState(false);
  useEffect(() => {
    setSigned(session.isSignedIn());
  }, []);
  if (!signed && !access?.password_login && !access?.key_login) return null;
  return (
    <Link href={signed ? "/" : "/signin"} className={styles.sign}>
      {signed ? "Workspace" : "Sign in"}
    </Link>
  );
}

export default function Reader({ children }: { children: ReactNode }) {
  const path = usePathname();

  const [q, setQuery] = useState("");
  const [open, toggle] = useState(false);
  const control = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const progress = useRef<HTMLSpanElement>(null);
  const [choice, choose] = useState(0);
  const searching = !!q.trim();
  const results = searching ? searchGuides(q) : [];
  useEffect(() => {
    const target = document.getElementById(window.location.hash.slice(1));
    if (!target) return;
    const align = () => {
      if (!target.isConnected || window.location.hash.slice(1) !== target.id)
        return;
      const { top } = target.getBoundingClientRect();
      if (top < 62 || top > window.innerHeight - 30)
        target.scrollIntoView({ block: "start", behavior: "instant" });
    };
    const frame = requestAnimationFrame(align);
    window.addEventListener("load", align, { once: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("load", align);
    };
  }, [path]);
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 881px)");
    const resize = () => {
      if (desktop.matches) toggle(false);
    };
    const track = () => {
      const length = document.documentElement.scrollHeight - window.innerHeight;
      if (progress.current)
        progress.current.style.transform =
          "scaleX(" +
          (length > 0 ? Math.max(0, Math.min(1, window.scrollY / length)) : 0) +
          ")";
    };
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
    const container = list.current;
    if (!container) return;
    if (q.trim()) {
      if (!choice) container.scrollTop = 0;
      const match = container.querySelector<HTMLElement>("[data-match=true]");
      if (match) {
        const top = match.offsetTop;
        if (
          top < container.scrollTop ||
          top + match.offsetHeight >
            container.scrollTop + container.clientHeight
        ) {
          container.scrollTop = top - container.clientHeight / 3;
        }
      }
      return;
    }
    const active = container.querySelector<HTMLElement>("a[aria-current]");
    if (active)
      container.scrollTop = Math.max(
        0,
        active.offsetTop - container.clientHeight / 2,
      );
  }, [path, open, q, choice]);
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if (event.defaultPrevented || document.querySelector('[role="dialog"]'))
        return;
      if (
        event.key === "/" &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !(event.target instanceof HTMLInputElement)
      ) {
        event.preventDefault();
        if (control.current?.getClientRects().length) toggle(true);
        requestAnimationFrame(() => field.current?.focus());
      }
      if (event.key === "Escape") {
        if (q) {
          setQuery("");
          return;
        }
        if (open) {
          toggle(false);
          control.current?.focus();
        } else field.current?.blur();
      }
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [open, q]);
  return (
    <div className={styles.reader}>
      <a className="sr-only focus:not-sr-only" href="#main-content">
        Skip to guide
      </a>
      <header className={styles.top}>
        <div>
          <button
            ref={control}
            className={styles.menu}
            onClick={() => toggle(!open)}
            aria-expanded={open}
            aria-controls="docs-navigation"
            aria-label={open ? "Close guides" : "Browse guides"}
          >
            {open ? <X size={19} /> : <Menu size={19} />}
          </button>
          <Link href="/" className={styles.brand}>
            <Mark className="h-7 w-7" />
            <span>GradeLLM</span>
          </Link>
          <Link href="/docs" className={styles.title}>
            Docs
          </Link>
          <div className={styles.theme}>
            <ThemeToggle />
          </div>
          <GitHubLink />
          {SITE_ONLY ? (
            <Link href="/docs/deployment#docker" className={styles.sign}>
              Install
            </Link>
          ) : (
            <WorkspaceLink />
          )}
        </div>
        <span className={styles.progress} ref={progress} aria-hidden />
      </header>
      <div className={styles.frame}>
        <nav
          id="docs-navigation"
          aria-label="Documentation"
          className={styles.sidebar}
          data-open={open}
        >
          <div className={styles.find}>
            <label className={styles.search}>
              <Search size={16} aria-hidden />
              <input
                ref={field}
                aria-label="Search guides"
                type="search"
                placeholder="Search guides and sections"
                value={q}
                onChange={(e) => {
                  setQuery(e.target.value);
                  choose(0);
                }}
                onKeyDown={(e) => {
                  if (
                    q.trim() &&
                    results.length &&
                    (e.key === "ArrowUp" || e.key === "ArrowDown")
                  ) {
                    e.preventDefault();
                    choose(
                      (choice +
                        results.length +
                        (e.key === "ArrowUp" ? -1 : 1)) %
                        results.length,
                    );
                    return;
                  }
                  if (
                    e.key !== "Enter" ||
                    e.nativeEvent.isComposing ||
                    !results.length
                  )
                    return;
                  e.preventDefault();
                  const destination = (results[choice] ?? results[0]).href;
                  setQuery("");
                  toggle(false);
                  if (destination !== path) window.location.assign(destination);
                  else document.getElementById("main-content")?.focus();
                }}
              />
              {!q && <kbd aria-hidden>/</kbd>}
            </label>
          </div>
          <div className={styles.index} ref={list}>
            {searching ? (
              <div className={styles.category}>
                <p className={styles.match} role="status">
                  {!results.length ? (
                    "No guides found"
                  ) : (
                    <>
                      {results.length}{" "}
                      {results.length === 1 ? "match" : "matches"}{" "}
                      <span className="sr-only">
                        Selected {results[choice]?.title}
                      </span>
                    </>
                  )}
                </p>
                {results.map((entry, i) => {
                  const Icon = entry.section ? Hash : glyphs[entry.guide.slug];
                  return (
                    <Link
                      href={entry.href}
                      key={entry.href}
                      data-match={choice === i}
                      onClick={() => {
                        setQuery("");
                        toggle(false);
                      }}
                    >
                      <Icon size={16} aria-hidden />
                      <span>
                        {entry.title}
                        <small>{entry.detail}</small>
                      </span>
                    </Link>
                  );
                })}
              </div>
            ) : (
              categories.map(({ id, label }) => {
                const matches = guides.filter((g) => g.group === id);
                if (!matches.length) return null;
                return (
                  <details
                    key={id + (q.trim() ? "-matches" : "")}
                    open
                    className={styles.category}
                  >
                    <summary className="list-none">
                      {label}
                      <ChevronDown size={14} aria-hidden />
                    </summary>
                    {matches.map((g) => {
                      const Icon = glyphs[g.slug];
                      return (
                        <Link
                          key={g.slug}
                          href={guideUrl(g)}
                          aria-current={
                            path === guideUrl(g) ? "page" : undefined
                          }
                          onClick={() => {
                            if (guideUrl(g) === path) {
                              setQuery("");
                              toggle(false);
                            }
                          }}
                        >
                          <Icon size={17} strokeWidth={1.7} aria-hidden />
                          <span>{g.nav}</span>
                        </Link>
                      );
                    })}
                  </details>
                );
              })
            )}
            {searching && results.length === 0 && (
              <button
                className={styles.clear}
                onClick={() => {
                  setQuery("");
                  field.current?.focus();
                }}
              >
                Clear search
              </button>
            )}
          </div>
        </nav>
        <main
          inert={open}
          id="main-content"
          tabIndex={-1}
          className={styles.main}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
