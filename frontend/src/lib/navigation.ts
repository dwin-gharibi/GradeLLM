const SAFE_PATH = /^\/(?!\/)[\w\-./~%?&=+#:@!$'()*,;[\]]*$/;

export function safeInternalPath(
  value: string | null | undefined,
  fallback = "/",
): string {
  if (!value) return fallback;

  const trimmed = value.trim();
  if (!trimmed.startsWith("/")) return fallback;
  if (trimmed.startsWith("//") || trimmed.startsWith("/\\")) return fallback;
  if (!SAFE_PATH.test(trimmed)) return fallback;

  try {
    const resolved = new URL(trimmed, "https://gradellm.invalid");
    if (resolved.origin !== "https://gradellm.invalid") return fallback;
    return `${resolved.pathname}${resolved.search}${resolved.hash}`;
  } catch {
    return fallback;
  }
}
