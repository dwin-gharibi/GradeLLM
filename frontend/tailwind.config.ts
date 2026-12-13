import type { Config } from "tailwindcss";

const rgb = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  darkMode: ["class", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        canvas: rgb("canvas"),
        surface: {
          DEFAULT: rgb("surface"),
          muted: rgb("surface-muted"),
          sunken: rgb("surface-sunken"),
        },
        ink: {
          DEFAULT: rgb("ink"),
          muted: rgb("ink-muted"),
          faint: rgb("ink-faint"),
        },
        line: { DEFAULT: rgb("line"), strong: rgb("line-strong") },
        accent: { DEFAULT: rgb("accent"), soft: rgb("accent-soft") },
        annotate: { DEFAULT: rgb("annotate"), soft: rgb("annotate-soft") },
        ok: { DEFAULT: rgb("ok"), soft: rgb("ok-soft") },
        warn: { DEFAULT: rgb("warn"), soft: rgb("warn-soft") },
        bad: { DEFAULT: rgb("bad"), soft: rgb("bad-soft") },
        series: {
          1: rgb("series-1"),
          2: rgb("series-2"),
          3: rgb("series-3"),
          4: rgb("series-4"),
          5: rgb("series-5"),
        },
        grid: rgb("grid"),
      },
      textColor: { accent: rgb("accent-ink") },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        display: ["var(--font-display)", "Georgia", "serif"],
        mono: [
          "var(--font-mono)",
          "ui-monospace",
          "SFMono-Regular",
          "monospace",
        ],
      },
      letterSpacing: {
        label: "0.07em",
        tight: "-0.011em",
        tighter: "-0.025em",
      },
      borderRadius: {
        DEFAULT: "var(--radius-sm)",
        md: "var(--radius-sm)",
        lg: "var(--radius)",
        xl: "calc(var(--radius) + 4px)",
      },
      boxShadow: {
        elevate: "var(--elevate)",
        "elevate-lg": "var(--elevate-lg)",
        glow: "var(--glow)",
      },
      keyframes: {
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
      },
      animation: { "fade-in": "fade-in 150ms ease-out" },
      transitionTimingFunction: { out: "cubic-bezier(0.16, 1, 0.3, 1)" },
    },
  },
  plugins: [],
};

export default config;
