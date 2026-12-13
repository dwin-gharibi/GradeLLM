"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <html lang="en">
      <body
        style={{
          background: "#0a0a0b",
          color: "#f4f4f5",
          fontFamily: "ui-sans-serif, system-ui, sans-serif",
          margin: 0,
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          padding: "2rem",
        }}
      >
        <div style={{ maxWidth: "34rem", textAlign: "center" }}>
          <h1 style={{ fontSize: "15px", fontWeight: 600, margin: 0 }}>
            GradeLLM could not start
          </h1>
          <p
            style={{ fontSize: "13px", color: "#a1a1aa", marginTop: "0.5rem" }}
          >
            The application shell itself failed to render, so nothing on the
            page can be trusted. This is a fault in the deployment rather than
            in your data.
          </p>
          <pre
            style={{
              marginTop: "1rem",
              padding: "0.75rem",
              border: "1px solid rgba(248,113,113,0.3)",
              background: "rgba(248,113,113,0.08)",
              color: "#f87171",
              borderRadius: "8px",
              textAlign: "left",
              fontSize: "11.5px",
              whiteSpace: "pre-wrap",
              wordBreak: "break-word",
            }}
          >
            {error.message || String(error)}
            {error.digest ? `\n\ndigest ${error.digest}` : ""}
          </pre>
          <button
            type="button"
            onClick={reset}
            style={{
              marginTop: "1.25rem",
              padding: "0.4rem 0.85rem",
              borderRadius: "6px",
              border: "none",
              background: "#6366f1",
              color: "white",
              fontSize: "12.5px",
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            Try again
          </button>
        </div>
      </body>
    </html>
  );
}
