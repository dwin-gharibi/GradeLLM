import { request, type JudgeAsk, type Judgement } from "@/lib/api";

export const JUDGE_MODES = [
  { name: "balanced", label: "Balanced" },
  { name: "strict", label: "Strict" },
  { name: "generous", label: "Generous" },
  { name: "educational", label: "Educational" },
] as const;

export interface JudgeProfile {
  id: string;
  slug: string;
  title: string;
  base_judge: string;
  instructions: string;
  mode: (typeof JUDGE_MODES)[number]["name"];
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export type ProfileDraft = Omit<
  JudgeProfile,
  "id" | "created_at" | "updated_at"
>;
export const PROFILE_LIST = "/judge-profiles/";
export const profileKeys = [(key: string) => key.startsWith(PROFILE_LIST)];

const detail = (id: string) => PROFILE_LIST + encodeURIComponent(id) + "/";

export const judgeProfiles = {
  create: (draft: ProfileDraft) =>
    request<JudgeProfile>(PROFILE_LIST, {
      method: "POST",
      body: JSON.stringify(draft),
    }),
  change: (id: string, changes: Partial<Omit<ProfileDraft, "slug">>) =>
    request<JudgeProfile>(detail(id), {
      method: "PATCH",
      body: JSON.stringify(changes),
    }),
  remove: (id: string) => request<void>(detail(id), { method: "DELETE" }),
  ask: (
    profile: JudgeProfile,
    body: Omit<JudgeAsk, "judges" | "mode" | "strategy">,
  ) =>
    request<Judgement>("/judge/", {
      method: "POST",
      body: JSON.stringify({
        ...body,
        judge_profile: profile.id,
        judge_profile_updated_at: profile.updated_at,
      }),
    }),
};
