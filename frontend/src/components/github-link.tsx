export function GitHubLink() {
  return (
    <a
      href="https://github.com/dwin-gharibi/GradeLLM"
      target="_blank"
      rel="noopener noreferrer"
      aria-label="GradeLLM on GitHub (opens in a new tab)"
      className="inline-flex h-9 shrink-0 items-center justify-center gap-2 rounded-lg border border-line-strong px-2 text-[13px] font-semibold text-ink transition-colors hover:border-ink-muted hover:bg-surface-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent xl:px-3"
    >
      <span
        aria-hidden
        className="size-[18px] bg-current"
        style={{
          mask: "url(/brand-icons/github-mono.svg) center / contain no-repeat",
        }}
      />
      <span className="hidden xl:inline">GitHub</span>
    </a>
  );
}
