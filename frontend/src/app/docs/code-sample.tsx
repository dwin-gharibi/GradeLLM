"use client";
import { Check, Copy } from "lucide-react";
import { useRef, useState } from "react";
import styles from "./docs.module.css";

export default function CodeSample({
  label,
  children,
}: {
  label: string;
  children: string;
}) {
  const [status, setStatus] = useState("");
  const code = useRef<HTMLElement>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(children.trim());
      setStatus("Copied");
    } catch {
      if (code.current) {
        const range = document.createRange();
        range.selectNodeContents(code.current);
        const selection = window.getSelection();
        selection?.removeAllRanges();
        selection?.addRange(range);
      }
      setStatus("Select and copy manually");
    }
  }
  return (
    <figure className={styles.code} dir="ltr">
      <figcaption>
        <span>{label}</span>
        <button
          type="button"
          aria-label={"Copy " + label}
          onClick={copy}
          onBlur={() => setStatus("")}
        >
          {status === "Copied" ? (
            <Check size={15} aria-hidden />
          ) : (
            <Copy size={15} aria-hidden />
          )}
          <span aria-live="polite">{status || "Copy"}</span>
        </button>
      </figcaption>
      <pre tabIndex={0} aria-label={label + " example"}>
        <code ref={code}>{children.trim()}</code>
      </pre>
    </figure>
  );
}
