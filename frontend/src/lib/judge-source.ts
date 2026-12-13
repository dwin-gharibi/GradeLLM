export function judgeSource(name: string, provider?: string): string {
  const id = name.trim().toLowerCase();
  if (id === "heuristic") return "Offline";
  if (/^langgraph(?:-|$)/.test(id)) return "LangGraph";
  switch (provider?.trim().toLowerCase()) {
    case "anthropic":
      return "Anthropic";
    case "litellm":
      return "LiteLLM";
    case "openrouter":
      return "OpenRouter";
    case "langgraph":
      return "LangGraph";
  }
  if (id === "openrouter" || id.startsWith("or-")) return "OpenRouter";
  if (/^claude(?:-|$)/.test(id)) return "Anthropic";
  if (/^litellm(?:-|$)/.test(id)) return "LiteLLM";
  return "Custom";
}
