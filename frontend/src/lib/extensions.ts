export const types = {
  skill: {
    title: "Custom skill",
    button: "New skill",
    description:
      "Find required or unwanted phrases and cite the first matching line.",
    tone: "bg-ok-soft text-ok",
  },
  plugin: {
    title: "Inspection plugin",
    button: "New plugin",
    description:
      "Run up to four inspections and custom skills on the same file.",
    tone: "bg-annotate-soft text-annotate",
  },
  mcp: {
    title: "MCP server",
    button: "Connect MCP",
    description:
      "Fetch a fixed reference from a trusted, read-only remote tool.",
    tone: "bg-accent-soft text-accent",
  },
};
export type Kind = keyof typeof types;
export interface Definition {
  tool: string;
  id: string;
  kind: Kind;
  name: string;
  title: string;
  description: string;
  checks: string[];
  terms: string[];
  avoid_terms: string[];
  case_sensitive: boolean;
  match_mode: "substring" | "whole_word";
  instructions: string;
  updated_at: string;
  sample: string;
  endpoint: string;
  remote_tool: string;
  arguments: Record<string, unknown>;
  has_token: boolean;
  is_active: boolean;
}
export const route = "/extensions/";
export const refresh = [route, "/skills/", "/tools/"];
export const path = (ext: Definition) => route + ext.id + "/";

export type Template = Pick<
  Definition,
  | "title"
  | "description"
  | "instructions"
  | "sample"
  | "terms"
  | "checks"
  | "avoid_terms"
  | "case_sensitive"
  | "match_mode"
>;
